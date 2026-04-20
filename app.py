from flask import Flask, render_template, request, redirect, url_for, flash, abort, send_file
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from models import db, User, URL, Payment, Domain, BioPage, BioLink
from forms import LoginForm, RegisterForm
from config import Config
from sqlalchemy import func
from datetime import datetime, timedelta
import qrcode
from io import BytesIO
import os
import json
import random
import string

app = Flask(__name__)
app.config.from_object(Config)

# Initialize extensions
db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please login to access this page.'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Create tables
with app.app_context():
    db.create_all()

    # Get admin user
    # Create default admin if not exists OR update existing admin
    admin = User.query.filter_by(username='admin').first()
    if not admin:
    # Create new admin
        admin = User(username='admin', email='admin@shorturl.com', is_admin=True)
        admin.set_password('admin123')  # Change this in production!
        db.session.add(admin)
        db.session.commit()
        print("✅ Default admin created! Username: admin, Password: admin123")
    else:
    # Update existing admin to ensure is_admin is True
        if not admin.is_admin:
            admin.is_admin = True
            db.session.commit()
            print("✅ Existing admin updated to is_admin=True")
        else:
            print("✅ Admin already exists with correct permissions")

    print("✅ Database created successfully!")
    


# ==================== PUBLIC ROUTES ====================

@app.route('/')
def index():
    """Landing page"""
    return render_template('index.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    """User login"""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    form = LoginForm()
    
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data).first()
        
        if user and user.check_password(form.password.data):
            login_user(user, remember=form.remember.data)
            flash('Welcome back!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page) if next_page else redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password.', 'error')
    
    return render_template('login.html', form=form)


@app.route('/register', methods=['GET', 'POST'])
def register():
    """User registration"""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    form = RegisterForm()
    
    if form.validate_on_submit():
        if User.query.filter_by(username=form.username.data).first():
            flash('Username already exists.', 'error')
            return render_template('register.html', form=form)
        
        if User.query.filter_by(email=form.email.data).first():
            flash('Email already registered.', 'error')
            return render_template('register.html', form=form)
        
        user = User(username=form.username.data, email=form.email.data)
        user.set_password(form.password.data)
        
        db.session.add(user)
        db.session.commit()
        
        flash('Account created successfully! Please login.', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html', form=form)


@app.route('/logout')
@login_required
def logout():
    """User logout"""
    logout_user()
    flash('Logged out successfully.', 'success')
    return redirect(url_for('index'))


@app.route('/<short_code>')
def redirect_url(short_code):
    """Redirect short URL to original"""
    url = URL.query.filter_by(short_code=short_code).first()
    
    if not url:
        abort(404)
    
    # Increment clicks
    url.clicks += 1
    db.session.commit()
    
    return redirect(url.original_url)


# ==================== DASHBOARD ROUTES ====================

@app.route('/dashboard')
@login_required
def dashboard():
    """Main dashboard with stats"""
    # Get stats
    total_urls = URL.query.filter_by(user_id=current_user.id).count()
    total_clicks = db.session.query(func.sum(URL.clicks)).filter_by(user_id=current_user.id).scalar() or 0
    
    # Recent links
    recent_urls = URL.query.filter_by(user_id=current_user.id).order_by(URL.created_at.desc()).limit(5).all()
    
    # Top performing link
    top_url = URL.query.filter_by(user_id=current_user.id).order_by(URL.clicks.desc()).first()
    
    return render_template('dashboard.html',
                         total_urls=total_urls,
                         total_clicks=total_clicks,
                         recent_urls=recent_urls,
                         top_url=top_url)


@app.route('/my-links')
@login_required
def my_links():
    """View all user's links"""
    urls = URL.query.filter_by(user_id=current_user.id).order_by(URL.created_at.desc()).all()
    total_clicks = db.session.query(func.sum(URL.clicks)).filter_by(user_id=current_user.id).scalar() or 0
    
    return render_template('my_links.html', 
                         urls=urls,
                         total_urls=len(urls),
                         total_clicks=total_clicks)

                         
@app.route('/shorten', methods=['POST'])
@login_required
def shorten():
    """Create short URL with optional expiration"""
    original_url = request.form.get('url', '').strip()
    custom_code = request.form.get('custom_code', '').strip()
    
    # PRO FEATURE: Expiration settings
    expires_at = request.form.get('expires_at', '').strip()
    max_clicks = request.form.get('max_clicks', '').strip()
     # ========== ADD THIS SECTION ==========
    # PREMIUM FEATURE: Pixel tracking
    facebook_pixel = None
    google_analytics = None
    
    if current_user.subscription_plan in ['premium', 'business']:
        facebook_pixel = request.form.get('facebook_pixel', '').strip() or None
        google_analytics = request.form.get('google_analytics', '').strip() or None
    # ======================================
    
    
    
    if not original_url:
        flash('Please enter a URL.', 'error')
        return redirect(url_for('dashboard'))
    
    # Add http:// if missing
    if not original_url.startswith(('http://', 'https://')):
        original_url = 'https://' + original_url
    
    # Check link limit for free users
    if current_user.subscription_plan == 'free':
        url_count = URL.query.filter_by(user_id=current_user.id).count()
        if url_count >= 10:
            flash('Free plan limited to 10 links. Upgrade for unlimited!', 'error')
            return redirect(url_for('pricing'))
    
    # Generate or use custom code
    if custom_code:
        # Check if custom code available
        if URL.query.filter_by(short_code=custom_code).first():
            flash('Custom code already taken.', 'error')
            return redirect(url_for('dashboard'))
        short_code = custom_code
    else:
        short_code = URL.generate_short_code()
    
    # Process expiration (PRO feature)
    expiry_date = None
    click_limit = None
    
    if current_user.subscription_plan in ['pro', 'premium', 'business']:
        # Process expiry date
        if expires_at:
            try:
                expiry_date = datetime.strptime(expires_at, '%Y-%m-%d')
            except ValueError:
                flash('Invalid expiry date format.', 'error')
                return redirect(url_for('dashboard'))
        
        # Process click limit
        if max_clicks:
            try:
                click_limit = int(max_clicks)
                if click_limit <= 0:
                    flash('Click limit must be positive.', 'error')
                    return redirect(url_for('dashboard'))
            except ValueError:
                flash('Invalid click limit.', 'error')
                return redirect(url_for('dashboard'))
    
    # Create URL
    new_url = URL(
        original_url=original_url,
        short_code=short_code,
        user_id=current_user.id,
        expires_at=expiry_date,
        max_clicks=click_limit,
        facebook_pixel=facebook_pixel,      # ← ADD
        google_analytics=google_analytics   # ← ADD
)
    
    
    db.session.add(new_url)
    db.session.commit()
    
    flash(f'Short URL created: {short_code}', 'success')
    return redirect(url_for('my_links'))

@app.route('/<short_code>')
def redirect_to_url(short_code):
    """Redirect with pixel tracking"""
    url = URL.query.filter_by(short_code=short_code).first_or_404()
    
    # Check if expired
    if url.is_expired():
        return render_template('expired.html', short_code=short_code), 410
    
    # Increment clicks
    url.clicks += 1
    
    # Check if reached max clicks
    if url.max_clicks and url.clicks >= url.max_clicks:
        url.is_active = False
    
    db.session.commit()
    
    # If pixels are set, show tracking page
    if url.facebook_pixel or url.google_analytics:
        return render_template('redirect_with_pixels.html', url=url)
    
    # Direct redirect if no pixels
    return redirect(url.original_url)
    

@app.route('/stats/<short_code>')
@login_required
def stats(short_code):
    """View URL statistics"""
    url = URL.query.filter_by(short_code=short_code).first_or_404()
    
    # Security check - only owner can view stats
    if url.user_id != current_user.id and not current_user.is_admin:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('my_links'))
    
    # Generate QR code URL
    qr_code_url = f"https://api.qrserver.com/v1/create-qr-code/?size=256x256&data={request.host_url}{short_code}"
    
    return render_template('stats.html',
                         url=url,
                         qr_code_url=qr_code_url,
                         short_url=f"{request.host_url}{short_code}")


@app.route('/qr/<short_code>')
@login_required
def generate_qr(short_code):
    """Generate QR code for URL"""
    url = URL.query.filter_by(short_code=short_code).first_or_404()
    
    # Security check
    if url.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    
    # Generate QR code
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(f"{request.host_url}{short_code}")
    qr.make(fit=True)
    
    img = qr.make_image(fill_color="black", back_color="white")
    
    # Save to BytesIO
    img_io = BytesIO()
    img.save(img_io, 'PNG')
    img_io.seek(0)
    
    return send_file(img_io, mimetype='image/png', as_attachment=True, download_name=f'{short_code}_qr.png')


@app.route('/delete/<int:url_id>', methods=['POST'])
@login_required
def delete_url(url_id):
    """Delete URL"""
    url = URL.query.get_or_404(url_id)
    
    # Security check
    if url.user_id != current_user.id and not current_user.is_admin:
        flash('Unauthorized action.', 'error')
        return redirect(url_for('my_links'))
    
    db.session.delete(url)
    db.session.commit()
    
    flash('URL deleted successfully.', 'success')
    return redirect(url_for('my_links'))


# ==================== SETTINGS ROUTES ====================
@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    """User settings page"""
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update_profile':
            new_email = request.form.get('email')
            
            # Check if email already exists (for other users)
            existing_user = User.query.filter_by(email=new_email).first()
            if existing_user and existing_user.id != current_user.id:
                flash('Email already in use.', 'error')
            else:
                current_user.email = new_email
                db.session.commit()
                flash('Profile updated successfully!', 'success')
        
        elif action == 'change_password':
            current_password = request.form.get('current_password')
            new_password = request.form.get('new_password')
            confirm_password = request.form.get('confirm_password')
            
            if not current_user.check_password(current_password):
                flash('Current password is incorrect.', 'error')
            elif new_password != confirm_password:
                flash('New passwords do not match.', 'error')
            elif len(new_password) < 6:
                flash('Password must be at least 6 characters.', 'error')
            else:
                current_user.set_password(new_password)
                db.session.commit()
                flash('Password changed successfully!', 'success')
        
        return redirect(url_for('settings'))
    
    return render_template('settings.html')



@app.route('/bio')
@login_required
def bio_pages():
    """Manage bio pages"""
    if current_user.subscription_plan not in ['premium', 'business']:
        flash('Bio pages require Premium plan.', 'error')
        return redirect(url_for('pricing'))
    
    pages = BioPage.query.filter_by(user_id=current_user.id).all()
    return render_template('bio_pages.html', pages=pages)


@app.route('/bio/create', methods=['POST'])
@login_required
def create_bio():
    slug = request.form.get('slug').strip().lower()
    title = request.form.get('title').strip()
    
    if BioPage.query.filter_by(slug=slug).first():
        flash('Slug already taken.', 'error')
        return redirect(url_for('bio_pages'))
    
    page = BioPage(user_id=current_user.id, slug=slug, title=title)
    db.session.add(page)
    db.session.commit()
    
    flash('Bio page created!', 'success')
    return redirect(url_for('edit_bio', page_id=page.id))


@app.route('/@<slug>')
def view_bio(slug):
    """Public bio page"""
    page = BioPage.query.filter_by(slug=slug, is_active=True).first_or_404()
    links = BioLink.query.filter_by(page_id=page.id, is_active=True).order_by(BioLink.position).all()
    return render_template('view_bio.html', page=page, links=links)


# ==================== ADMIN ROUTES ====================
@app.route('/admin')
@login_required
def admin_dashboard():
    """Admin dashboard"""
    if not current_user.is_admin:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('dashboard'))
    
    total_users = User.query.count()
    total_urls = URL.query.count()
    total_clicks = db.session.query(func.sum(URL.clicks)).scalar() or 0
    total_domains = Domain.query.count()
    
    recent_users = User.query.order_by(User.created_at.desc()).limit(10).all()
    recent_urls = URL.query.order_by(URL.created_at.desc()).limit(10).all()
    
    top_users = db.session.query(
        User,
        func.sum(URL.clicks).label('total_clicks')
    ).join(URL).group_by(User.id).order_by(func.sum(URL.clicks).desc()).limit(5).all()
    
    return render_template(
        'admin_dashboard.html',
        total_users=total_users,
        total_urls=total_urls,
        total_clicks=total_clicks,
        total_domains=total_domains,
        recent_users=recent_users,
        recent_urls=recent_urls,
        top_users=top_users
    )

@app.route('/admin/users')
@login_required
def admin_users():
    """Admin users management"""
    if not current_user.is_admin:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('dashboard'))
    
    users = User.query.order_by(User.created_at.desc()).all()
    
    # Get URL count for each user
    user_stats = []
    for user in users:
        url_count = URL.query.filter_by(user_id=user.id).count()
        total_clicks = db.session.query(func.sum(URL.clicks)).filter_by(user_id=user.id).scalar() or 0
        user_stats.append({
            'user': user,
            'url_count': url_count,
            'total_clicks': total_clicks
        })
    
    return render_template('admin_users.html', user_stats=user_stats)


@app.route('/admin/delete-user/<int:user_id>', methods=['POST'])
@login_required
def admin_delete_user(user_id):
    """Admin delete user"""
    if not current_user.is_admin:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('dashboard'))
    
    user = User.query.get_or_404(user_id)
    
    # Prevent deleting yourself
    if user.id == current_user.id:
        flash('You cannot delete your own account!', 'error')
        return redirect(url_for('admin_users'))
    
    # Prevent deleting other admins
    if user.is_admin:
        flash('Cannot delete admin users!', 'error')
        return redirect(url_for('admin_users'))
    
    db.session.delete(user)
    db.session.commit()
    
    flash(f'User {user.username} deleted successfully.', 'success')
    return redirect(url_for('admin_users'))

# ==================== NEW ADMIN ROUTES ====================

@app.route('/admin/all-links')
@login_required
def admin_all_links():
    """Admin view all links"""
    if not current_user.is_admin:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all URLs with owner info
    all_urls = URL.query.order_by(URL.created_at.desc()).all()
    total_clicks = db.session.query(func.sum(URL.clicks)).scalar() or 0
    
    return render_template('admin_all_links.html', 
                         urls=all_urls,
                         total_urls=len(all_urls),
                         total_clicks=total_clicks)


@app.route('/admin/analytics')
@login_required
def admin_analytics():
    """Admin analytics dashboard"""
    if not current_user.is_admin:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('dashboard'))
    
    # Total stats
    total_users = User.query.count()
    total_urls = URL.query.count()
    total_clicks = db.session.query(func.sum(URL.clicks)).scalar() or 0
    
    # User growth (last 7 days)
    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    new_users_week = User.query.filter(User.created_at >= seven_days_ago).count()
    
    # URL growth (last 7 days)
    new_urls_week = URL.query.filter(URL.created_at >= seven_days_ago).count()
    
    # Clicks this week
    urls_this_week = URL.query.filter(URL.created_at >= seven_days_ago).all()
    clicks_this_week = sum(url.clicks for url in urls_this_week)
    
    # Top 10 most clicked URLs
    top_urls = URL.query.order_by(URL.clicks.desc()).limit(10).all()
    
    # Most active users
    active_users = db.session.query(
        User,
        func.count(URL.id).label('url_count'),
        func.sum(URL.clicks).label('total_clicks')
    ).join(URL).group_by(User.id).order_by(func.sum(URL.clicks).desc()).limit(10).all()
    
    return render_template('admin_analytics.html',
                         total_users=total_users,
                         total_urls=total_urls,
                         total_clicks=total_clicks,
                         new_users_week=new_users_week,
                         new_urls_week=new_urls_week,
                         clicks_this_week=clicks_this_week,
                         top_urls=top_urls,
                         active_users=active_users)

@app.route('/admin/settings', methods=['GET', 'POST'])
@login_required
def admin_settings():
    """Admin system settings"""
    if not current_user.is_admin:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        # Change Email
        if action == 'change_email':
            new_email = request.form.get('new_email', '').strip()
            
            if not new_email:
                flash('Please enter a new email.', 'error')
            elif User.query.filter_by(email=new_email).first():
                flash('Email already taken.', 'error')
            else:
                current_user.email = new_email
                db.session.commit()
                flash('Email updated successfully!', 'success')
        
        # Change Password
        elif action == 'change_password':
            current_password = request.form.get('current_password')
            new_password = request.form.get('new_password')
            confirm_password = request.form.get('confirm_password')
            
            if not current_user.check_password(current_password):
                flash('Current password is incorrect.', 'error')
            elif len(new_password) < 6:
                flash('Password must be at least 6 characters.', 'error')
            elif new_password != confirm_password:
                flash('Passwords do not match.', 'error')
            else:
                current_user.set_password(new_password)
                db.session.commit()
                flash('Password changed successfully!', 'success')
        
        # Promote User to Admin
        elif action == 'create_admin':
            new_username = request.form.get('new_admin_username')
            
            user = User.query.filter_by(username=new_username).first()
            if user:
                user.is_admin = True
                db.session.commit()
                flash(f'{new_username} is now an admin!', 'success')
            else:
                flash('User not found!', 'error')
        
        # Remove Admin Privileges
        elif action == 'remove_admin':
            remove_username = request.form.get('remove_admin_username')
            
            if remove_username == current_user.username:
                flash('You cannot remove your own admin privileges!', 'error')
            else:
                user = User.query.filter_by(username=remove_username).first()
                if user:
                    user.is_admin = False
                    db.session.commit()
                    flash(f'{remove_username} is no longer an admin.', 'success')
                else:
                    flash('User not found!', 'error')
        
        return redirect(url_for('admin_settings'))
    
    # Get all admins
    admins = User.query.filter_by(is_admin=True).all()
    all_users = User.query.filter_by(is_admin=False).all()
    
    return render_template('admin_settings.html', admins=admins, all_users=all_users)

            
@app.route('/admin/delete-link/<int:url_id>', methods=['POST'])
@login_required
def admin_delete_link(url_id):
    """Admin delete any link"""
    if not current_user.is_admin:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('dashboard'))
    
    url = URL.query.get_or_404(url_id)
    db.session.delete(url)
    db.session.commit()
    
    flash('Link deleted successfully.', 'success')
    return redirect(url_for('admin_all_links'))
    

# ==================== PRICING & SUBSCRIPTION ROUTES ====================

@app.route('/pricing')
def pricing():
    """Pricing page"""
    return render_template('pricing.html')


@app.route('/subscribe/<plan>/<duration>')
@login_required
def subscribe(plan, duration):
    """Initiate subscription payment"""
    
    # Define pricing (in Naira)
    pricing = {
        'pro': {'monthly': 10000, 'yearly': 100000},
        'premium': {'monthly': 20000, 'yearly': 200000},
        'business': {'monthly': 50000, 'yearly': 500000}
    }
    
    if plan not in pricing or duration not in pricing[plan]:
        flash('Invalid subscription plan.', 'error')
        return redirect(url_for('pricing'))
    
    amount = pricing[plan][duration]
    
    # Generate unique reference
    reference = f"SUB_{current_user.id}_{int(datetime.utcnow().timestamp())}"
    
    # Create payment record
    payment = Payment(
        user_id=current_user.id,
        reference=reference,
        amount=amount * 100,  # Convert to kobo
        plan=plan,
        duration=duration,
        status='pending'
    )
    db.session.add(payment)
    db.session.commit()
    
    return render_template('payment.html',
                         plan=plan,
                         duration=duration,
                         amount=amount,
                         reference=reference,
                         email=current_user.email,
                         paystack_public_key=app.config['PAYSTACK_PUBLIC_KEY'])


@app.route('/payment/verify/<reference>')
@login_required
def verify_payment(reference):
    """Verify Paystack payment"""
    
    payment = Payment.query.filter_by(reference=reference).first_or_404()
    
    # Security check
    if payment.user_id != current_user.id:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('dashboard'))
    
    # Check if already verified
    if payment.status == 'success':
        flash('Payment already verified!', 'success')
        return redirect(url_for('dashboard'))
    
    # Verify with Paystack
    headers = {
        'Authorization': f'Bearer {app.config["PAYSTACK_SECRET_KEY"]}',
        'Content-Type': 'application/json'
    }
    
    try:
        response = requests.get(
            f'https://api.paystack.co/transaction/verify/{reference}',
            headers=headers
        )
        
        result = response.json()
        
        if result['status'] and result['data']['status'] == 'success':
            # Payment successful!
            payment.status = 'success'
            payment.verified_at = datetime.utcnow()
            payment.paystack_response = json.dumps(result['data'])
            
            # Update user subscription
            current_user.subscription_plan = payment.plan
            current_user.subscription_status = 'active'
            
            # Calculate expiry date
            if payment.duration == 'monthly':
                current_user.subscription_expires = datetime.utcnow() + timedelta(days=30)
            else:  # yearly
                current_user.subscription_expires = datetime.utcnow() + timedelta(days=365)
            
            db.session.commit()
            
            flash(f'Payment successful! You are now on {payment.plan.upper()} plan.', 'success')
            return redirect(url_for('dashboard'))
        else:
            payment.status = 'failed'
            payment.paystack_response = json.dumps(result)
            db.session.commit()
            
            flash('Payment verification failed. Please try again.', 'error')
            return redirect(url_for('pricing'))
            
    except Exception as e:
        print(f"Payment verification error: {e}")
        flash('Error verifying payment. Please contact support.', 'error')
        return redirect(url_for('pricing'))


@app.route('/subscription')
@login_required
def subscription_info():
    """View subscription details"""
    payments = Payment.query.filter_by(user_id=current_user.id).order_by(Payment.created_at.desc()).all()
    return render_template('subscription.html', payments=payments)


@app.route('/cancel-subscription', methods=['POST'])
@login_required
def cancel_subscription():
    """Cancel subscription"""
    current_user.subscription_status = 'cancelled'
    db.session.commit()
    
    flash('Subscription cancelled. Access will continue until expiry date.', 'success')
    return redirect(url_for('subscription_info'))

    import dns.resolver  # We'll add this to requirements.txt

# ==================== CUSTOM DOMAIN ROUTES ====================

@app.route('/domains')
@login_required
def domains():
    """Manage custom domains"""
    
    # Check if user has Business plan
    if current_user.subscription_plan not in ['business', 'enterprise']:
        flash('Custom domains are only available on Business and Enterprise plans.', 'error')
        return redirect(url_for('pricing'))
    
    user_domains = Domain.query.filter_by(user_id=current_user.id).order_by(Domain.created_at.desc()).all()
    
    # Business plan: 1 domain, Enterprise: unlimited
    domain_limit = 1 if current_user.subscription_plan == 'business' else 999
    can_add_more = len(user_domains) < domain_limit
    
    return render_template('domains.html', 
                         domains=user_domains, 
                         can_add_more=can_add_more,
                         domain_limit=domain_limit)


@app.route('/domains/add', methods=['POST'])
@login_required
def add_domain():
    """Add new custom domain"""
    
    if current_user.subscription_plan not in ['business', 'enterprise']:
        flash('Custom domains require Business or Enterprise plan.', 'error')
        return redirect(url_for('pricing'))
    
    domain_name = request.form.get('domain_name', '').strip().lower()
    
    # Validate domain format
    if not domain_name:
        flash('Please enter a domain name.', 'error')
        return redirect(url_for('domains'))
    
    # Remove http/https if user added it
    domain_name = domain_name.replace('http://', '').replace('https://', '').replace('www.', '')
    
    # Check if domain already exists
    existing = Domain.query.filter_by(domain_name=domain_name).first()
    if existing:
        flash('This domain is already registered.', 'error')
        return redirect(url_for('domains'))
    
    # Check domain limit
    user_domains = Domain.query.filter_by(user_id=current_user.id).count()
    domain_limit = 1 if current_user.subscription_plan == 'business' else 999
    
    if user_domains >= domain_limit:
        flash(f'You have reached your domain limit ({domain_limit}).', 'error')
        return redirect(url_for('domains'))
    
    # Create domain
    verification_code = Domain.generate_verification_code()
    
    new_domain = Domain(
        user_id=current_user.id,
        domain_name=domain_name,
        verification_code=verification_code,
        status='pending'
    )
    
    db.session.add(new_domain)
    db.session.commit()
    
    flash(f'Domain {domain_name} added! Please verify ownership.', 'success')
    return redirect(url_for('domains'))


@app.route('/domains/verify/<int:domain_id>')
@login_required
def verify_domain(domain_id):
    """Verify domain ownership via DNS"""
    
    domain = Domain.query.get_or_404(domain_id)
    
    # Security check
    if domain.user_id != current_user.id:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('domains'))
    
    if domain.status == 'verified':
        flash('Domain already verified!', 'success')
        return redirect(url_for('domains'))
    
    try:
        # Check for TXT record
        answers = dns.resolver.resolve(domain.domain_name, 'TXT')
        
        for rdata in answers:
            txt_value = rdata.to_text().strip('"')
            
            # Check if verification code exists in TXT record
            if domain.verification_code in txt_value:
                # Verified!
                domain.status = 'verified'
                domain.verified_at = datetime.utcnow()
                domain.last_checked = datetime.utcnow()
                db.session.commit()
                
                flash(f'Domain {domain.domain_name} verified successfully!', 'success')
                return redirect(url_for('domains'))
        
        # Verification code not found
        domain.last_checked = datetime.utcnow()
        db.session.commit()
        
        flash('Verification failed. Please ensure TXT record is set correctly.', 'error')
        return redirect(url_for('domains'))
        
    except dns.resolver.NXDOMAIN:
        flash('Domain not found. Please check the domain name.', 'error')
        return redirect(url_for('domains'))
    except dns.resolver.NoAnswer:
        flash('No TXT record found. Please add the verification record.', 'error')
        return redirect(url_for('domains'))
    except Exception as e:
        print(f"DNS verification error: {e}")
        flash('Error verifying domain. Please try again later.', 'error')
        return redirect(url_for('domains'))


@app.route('/domains/delete/<int:domain_id>', methods=['POST'])
@login_required
def delete_domain(domain_id):
    """Delete custom domain"""
    
    domain = Domain.query.get_or_404(domain_id)
    
    # Security check
    if domain.user_id != current_user.id:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('domains'))
    
    db.session.delete(domain)
    db.session.commit()
    
    flash(f'Domain {domain.domain_name} deleted successfully.', 'success')
    return redirect(url_for('domains'))


@app.route('/domains/toggle/<int:domain_id>', methods=['POST'])
@login_required
def toggle_domain(domain_id):
    """Activate/deactivate domain"""
    
    domain = Domain.query.get_or_404(domain_id)
    
    # Security check
    if domain.user_id != current_user.id:
        flash('Unauthorized access.', 'error')
        return redirect(url_for('domains'))
    
    if domain.status != 'verified':
        flash('Please verify domain first.', 'error')
        return redirect(url_for('domains'))
    
    # Toggle status
    if domain.status == 'active':
        domain.status = 'verified'
        flash(f'Domain {domain.domain_name} deactivated.', 'success')
    else:
        domain.status = 'active'
        flash(f'Domain {domain.domain_name} activated!', 'success')
    
    db.session.commit()
    return redirect(url_for('domains'))


# ==================== CUSTOM DOMAIN REDIRECT ====================

@app.before_request
def handle_custom_domain():
    """Handle requests from custom domains"""
    
    # Get the host from request
    host = request.host.lower()
    
    # Skip if it's our main domain
    if 'localhost' in host or 'shorturl' in host or '127.0.0.1' in host:
        return None
    
    # Check if this is a custom domain
    domain = Domain.query.filter_by(domain_name=host, status='active').first()
    
    if domain:
        # This is a custom domain - extract short code from path
        path = request.path.strip('/')
        
        if path:
            # Look for URL with this short code belonging to domain owner
            url = URL.query.filter_by(short_code=path, user_id=domain.user_id).first()
            
            if url:
                # Increment clicks
                url.clicks += 1
                db.session.commit()
                
                # Redirect to original URL
                return redirect(url.original_url)
            else:
                return "Short URL not found", 404
        else:
            # No path - show landing page
            return f"Welcome to {domain.domain_name} - Powered by ShortURL Pro", 200
    
    return None
    
# ==================== ERROR HANDLERS ====================

@app.errorhandler(404)
def not_found(e):
    return render_template('index.html'), 404


if __name__ == '__main__':
    app.run(debug=True)