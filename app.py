from flask import Flask, render_template, request, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import pdfplumber
from docx import Document as DocxDocument
from googletrans import Translator
import os
import time
import logging

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# --- Configuration ---
app.config['SECRET_KEY'] = 'your-secret-key-here'
app.config['SQLALCHEMY_DATABASE_URI'] = 'mysql+pymysql://root:root@localhost/legal_translator'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'uploads'

# Initialize db with app
db = SQLAlchemy(app)

# --- Database Models ---
class Document(db.Model):
    __tablename__ = 'documents'
    id = db.Column(db.Integer, primary_key=True)
    original_filename = db.Column(db.String(255), nullable=False)
    processed_text = db.Column(db.Text, nullable=True)
    simplified_text = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    translations = db.relationship('Translation', backref='document', lazy=True)

class Translation(db.Model):
    __tablename__ = 'translations'
    id = db.Column(db.Integer, primary_key=True)
    language_code = db.Column(db.String(10), nullable=False)
    translated_text = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id'), nullable=False)

# --- Text Extraction Functions ---
def extract_text_from_pdf(file_path):
    text = ""
    try:
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    except Exception as e:
        logger.error(f"Error extracting text from PDF: {str(e)}")
        raise
    return text

def extract_text_from_docx(file_path):
    text = ""
    try:
        doc = DocxDocument(file_path)
        for paragraph in doc.paragraphs:
            text += paragraph.text + "\n"
    except Exception as e:
        logger.error(f"Error extracting text from DOCX: {str(e)}")
        raise
    return text

# --- Simplification Function ---
LEGAL_GLOSSARY = {
    "hereinafter": "later in this document",
    "hereby": "by this",
    "herein": "in this",
    "forthwith": "immediately",
    "witnesseth": "witnesses",
    "shall": "must",
    "shall not": "must not",
    "party of the first part": "first party",
    "party of the second part": "second party",
    "notwithstanding": "despite",
    "pursuant to": "under",
    # Add more terms as needed
}

def simplify_text(text):
    simplified_text = text
    for complex_term, simple_term in LEGAL_GLOSSARY.items():
        simplified_text = simplified_text.replace(complex_term, simple_term)
        simplified_text = simplified_text.replace(complex_term.title(), simple_term)
        simplified_text = simplified_text.replace(complex_term.upper(), simple_term)
    return simplified_text

# --- Translation Function with Improved Error Handling ---
def translate_text(text, dest_language, max_retries=3):
    translator = Translator()
    
    # If text is empty or too short, return as is
    if not text or len(text.strip()) < 5:
        return text
    
    # Split text into chunks to avoid API limits
    max_chunk_size = 4500  # Google Translate has a limit of 5000 characters
    chunks = [text[i:i+max_chunk_size] for i in range(0, len(text), max_chunk_size)]
    
    translated_chunks = []
    
    for chunk in chunks:
        for attempt in range(max_retries):
            try:
                translation = translator.translate(chunk, dest=dest_language)
                if translation and hasattr(translation, 'text'):
                    translated_chunks.append(translation.text)
                    break
                else:
                    logger.warning(f"Empty translation response for {dest_language}, attempt {attempt + 1}")
                    if attempt == max_retries - 1:
                        translated_chunks.append(chunk)  # Fallback to original text
                    time.sleep(1)  # Wait before retrying
            except Exception as e:
                logger.error(f"Translation error for {dest_language}: {str(e)}, attempt {attempt + 1}")
                if attempt == max_retries - 1:
                    translated_chunks.append(chunk)  # Fallback to original text
                time.sleep(1)  # Wait before retrying
    
    return " ".join(translated_chunks)

# Language code to name mapping
LANGUAGE_NAMES = {
    'hi': 'Hindi',
    'te': 'Telugu',
    'ta': 'Tamil',
    'ml': 'Malayalam',
    'kn': 'Kannada'
}

# --- Flask Routes ---
@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        if 'file' not in request.files:
            return redirect(request.url)
        file = request.files['file']
        if file.filename == '':
            return redirect(request.url)

        if file:
            # Get selected languages
            selected_languages = request.form.getlist('languages')
            if not selected_languages:
                selected_languages = ['hi', 'te', 'ta', 'ml', 'kn']  # Default to all
                
            # Save file
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], file.filename)
            file.save(file_path)

            # Extract text
            file_extension = file.filename.rsplit('.', 1)[1].lower()
            original_text = ""
            try:
                if file_extension == 'pdf':
                    original_text = extract_text_from_pdf(file_path)
                elif file_extension in ['docx', 'doc']:
                    original_text = extract_text_from_docx(file_path)
                else:
                    return "Unsupported file type", 400
            except Exception as e:
                return f"Error processing file: {str(e)}", 500

            # Simplify text
            simplified_english_text = simplify_text(original_text)

            # Save to database
            new_doc = Document(
                original_filename=file.filename, 
                processed_text=original_text, 
                simplified_text=simplified_english_text
            )
            db.session.add(new_doc)
            db.session.commit()

            # Translate to selected languages
            for lang_code in selected_languages:
                translated_text = translate_text(simplified_english_text, lang_code)
                new_translation = Translation(
                    language_code=lang_code, 
                    translated_text=translated_text, 
                    document_id=new_doc.id
                )
                db.session.add(new_translation)
            
            db.session.commit()

            # Clean up
            try:
                os.remove(file_path)
            except:
                pass  # Ignore errors if file doesn't exist

            return redirect(url_for('results', document_id=new_doc.id))

    return render_template('index.html')

@app.route('/results/<int:document_id>')
def results(document_id):
    doc = Document.query.get_or_404(document_id)
    translations = Translation.query.filter_by(document_id=document_id).all()
    translation_dict = {t.language_code: t.translated_text for t in translations}
    return render_template('results.html', document=doc, translations=translation_dict, language_names=LANGUAGE_NAMES)

# Initialize database
with app.app_context():
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True)