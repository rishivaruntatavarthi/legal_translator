from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class Document(db.Model):
    __tablename__ = 'documents'
    id = db.Column(db.Integer, primary_key=True)
    original_filename = db.Column(db.String(255), nullable=False)
    processed_text = db.Column(db.Text, nullable=True)  # Extracted text
    simplified_text = db.Column(db.Text, nullable=True) # Simplified English text
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationship to translations
    translations = db.relationship('Translation', backref='document', lazy=True)

class Translation(db.Model):
    __tablename__ = 'translations'
    id = db.Column(db.Integer, primary_key=True)
    language_code = db.Column(db.String(10), nullable=False) # 'hi', 'te', 'ta', etc.
    translated_text = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Foreign Key to the original document
    document_id = db.Column(db.Integer, db.ForeignKey('documents.id'), nullable=False)