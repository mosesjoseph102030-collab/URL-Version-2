from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import string
import random

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    is_admin = db.Column(db.Boolean, default=False)  
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Add this to User model relationships section
    
    subscription_plan = db.Column(db.String(20), default='free')  # free, pro, premium, business
    subscription_status = db.Column(db.String(20), default='inactive')  # inactive, active, expired
    subscription_expires = db.Column(db.DateTime, nullable=True)

    urls = db.relationship('URL', backref='owner', lazy=True, cascade='all, delete-orphan')
    payments = db.relationship('Payment', backref='user', lazy=True, cascade='all, delete-orphan')
    # domains = db.relationship('Domain', backref='owner', lazy=True, cascade='all, delete-orphan')  # ← THIS ONE!

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def __repr__(self):
        return f'<User {self.username}>'


class URL(db.Model):
    __tablename__ = 'urls'
    
    id = db.Column(db.Integer, primary_key=True)
    original_url = db.Column(db.Text, nullable=False)
    short_code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    clicks = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # ========== ADD THESE NEW FIELDS ==========
    expires_at = db.Column(db.DateTime, nullable=True)  # Expiry date
    max_clicks = db.Column(db.Integer, nullable=True)   # Click limit
    is_active = db.Column(db.Boolean, default=True)     # Active status

     # ========== ADD PIXEL TRACKING ==========
    facebook_pixel = db.Column(db.String(50), nullable=True)  # Facebook Pixel ID
    google_analytics = db.Column(db.String(50), nullable=True)  # Google Analytics ID
    # ========================================

    def __repr__(self):
        return f'<URL {self.short_code}>'
    
    def is_expired(self):
        """Check if link has expired"""
        if not self.is_active:
            return True
        
        # Check date expiration
        if self.expires_at and datetime.utcnow() > self.expires_at:
            return True
        
        # Check click limit
        if self.max_clicks and self.clicks >= self.max_clicks:
            return True
        
        return False
    
    @staticmethod
    def generate_short_code(length=6):
        characters = string.ascii_letters + string.digits
        while True:
            code = ''.join(random.choice(characters) for _ in range(length))
            if not URL.query.filter_by(short_code=code).first():
                return code

class Payment(db.Model):
    __tablename__ = 'payments'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    reference = db.Column(db.String(100), unique=True, nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)  # Amount in kobo
    plan = db.Column(db.String(20), nullable=False)  # pro, premium, business
    duration = db.Column(db.String(20), nullable=False)  # monthly, yearly
    status = db.Column(db.String(20), default='pending')  # pending, success, failed
    paystack_response = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    verified_at = db.Column(db.DateTime, nullable=True)
    
    def __repr__(self):
        return f'<Payment {self.reference}>'


class BioPage(db.Model):
    __tablename__ = 'bio_pages'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    slug = db.Column(db.String(50), unique=True, nullable=False, index=True)
    title = db.Column(db.String(100), nullable=False)
    bio = db.Column(db.Text, nullable=True)
    avatar_url = db.Column(db.String(500), nullable=True)
    theme = db.Column(db.String(20), default='default')
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref='bio_pages')
    links = db.relationship('BioLink', backref='page', cascade='all, delete-orphan')


class BioLink(db.Model):
    __tablename__ = 'bio_links'
    
    id = db.Column(db.Integer, primary_key=True)
    page_id = db.Column(db.Integer, db.ForeignKey('bio_pages.id'), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    url = db.Column(db.Text, nullable=False)
    icon = db.Column(db.String(50), default='link')
    position = db.Column(db.Integer, default=0)
    clicks = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)

class Domain(db.Model):
    __tablename__ = 'domains'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    domain_name = db.Column(db.String(255), unique=True, nullable=False, index=True)
    verification_code = db.Column(db.String(50), unique=True, nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, verified, active, suspended
    verified_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_checked = db.Column(db.DateTime, nullable=True)
    
    # NO user relationship here! User model already has it via backref
    user = db.relationship('User', backref='domains')
    def __repr__(self):
        return f'<Domain {self.domain_name}>'
    
    @staticmethod
    def generate_verification_code():
        """Generate unique verification code"""
        return ''.join(random.choices(string.ascii_letters + string.digits, k=32))
    def __repr__(self):
        return f'<URL {self.short_code}>'
    
    @staticmethod
    def generate_short_code(length=6):
        characters = string.ascii_letters + string.digits
        while True:
            code = ''.join(random.choice(characters) for _ in range(length))
            if not URL.query.filter_by(short_code=code).first():
                return code