from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
from flask import render_template, flash, redirect, url_for, request, abort
from flask_login import current_user, login_user, logout_user, login_required
import sqlalchemy as sa
from app import app, db
from app.forms import LoginForm, RegistrationForm, EditProfileForm, \
    EmptyForm, PostForm, ResetPasswordRequestForm, ResetPasswordForm
from app.models import User, Post, utcnow
from app.email import send_password_reset_email


# =====================================================================
#   ДОПОМІЖНІ ФУНКЦІЇ
# =====================================================================

# Повернути користувача на сторінку, з якої він натиснув кнопку
# (тільки якщо це наш сайт — захист від підміни адреси)
def redirect_back(default='index'):
    target = request.referrer
    if target and urlsplit(target).netloc == request.host:
        return redirect(target)
    return redirect(url_for(default))


# Знайти пост і перевірити, що він МІЙ (інакше 404 або 403 "Заборонено")
def get_own_post(id):
    post = db.get_or_404(Post, id)
    if post.user_id != current_user.id:
        abort(403)
    return post


# Місцевий час із форми → UTC.
# tz_offset від браузера = (UTC − місцевий) у хвилинах; для Києва взимку це -120
def local_to_utc(local_dt, tz_offset):
    try:
        minutes = int(tz_offset)
    except (TypeError, ValueError):
        minutes = 0
    return (local_dt + timedelta(minutes=minutes)).replace(tzinfo=timezone.utc)


# Прочитати "Publish at" з форми (None, якщо порожньо)
def parse_publish_at(form):
    if form.publish_at.data is None:
        return None
    return local_to_utc(form.publish_at.data, form.tz_offset.data)


# Додає в УСІ шаблони порожню форму action_form —
# з неї беремо CSRF-токен для кнопок лайку, репосту, архіву, видалення
@app.context_processor
def inject_action_form():
    return {'action_form': EmptyForm()}


# =====================================================================
#   ЗАГАЛЬНЕ
# =====================================================================

@app.before_request
def before_request():
    if current_user.is_authenticated:
        current_user.last_seen = datetime.now(timezone.utc)
        db.session.commit()


# ---------- Головна: новий пост + стрічка ----------
@app.route('/', methods=['GET', 'POST'])
@app.route('/index', methods=['GET', 'POST'])
@login_required
def index():
    form = PostForm()
    if form.validate_on_submit():
        post = Post(body=form.post.data, author=current_user)

        # Натиснули "Save as draft" → чернетка
        if form.draft.data:
            post.status = 'draft'
            flash('Draft saved. You can find it in "My posts".')

        # Натиснули "Publish"
        else:
            post.status = 'published'
            when = parse_publish_at(form)
            # Час у майбутньому → відкладений пост
            if when is not None and when > utcnow():
                post.timestamp = when
                flash('Your post is scheduled!')
            # Порожньо або минулий час → публікуємо зараз
            else:
                flash('Your post is now live!')

        db.session.add(post)
        db.session.commit()
        return redirect(url_for('index'))

    page = request.args.get('page', 1, type=int)
    posts = db.paginate(current_user.following_posts(), page=page,
                        per_page=app.config['POSTS_PER_PAGE'], error_out=False)
    next_url = url_for('index', page=posts.next_num) \
        if posts.has_next else None
    prev_url = url_for('index', page=posts.prev_num) \
        if posts.has_prev else None
    return render_template('index.html', title='Home', form=form,
                           posts=posts.items, next_url=next_url,
                           prev_url=prev_url)


# ---------- Explore: усі видимі пости (без репостів, щоб не було дублів) ----------
@app.route('/explore')
@login_required
def explore():
    page = request.args.get('page', 1, type=int)
    query = (sa.select(Post)
             .where(Post.visible())                  # НОВЕ
             .where(Post.repost_of_id.is_(None))     # НОВЕ: без репостів
             .order_by(Post.timestamp.desc()))
    posts = db.paginate(query, page=page,
                        per_page=app.config['POSTS_PER_PAGE'], error_out=False)
    next_url = url_for('explore', page=posts.next_num) \
        if posts.has_next else None
    prev_url = url_for('explore', page=posts.prev_num) \
        if posts.has_prev else None
    return render_template('index.html', title='Explore', posts=posts.items,
                           next_url=next_url, prev_url=prev_url)


# =====================================================================
#   КОРИСТУВАЧІ
# =====================================================================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    form = LoginForm()
    if form.validate_on_submit():
        user = db.session.scalar(
            sa.select(User).where(User.username == form.username.data))
        if user is None or not user.check_password(form.password.data):
            flash('Invalid username or password')
            return redirect(url_for('login'))
        login_user(user, remember=form.remember_me.data)
        next_page = request.args.get('next')
        if not next_page or urlsplit(next_page).netloc != '':
            next_page = url_for('index')
        return redirect(next_page)
    return render_template('login.html', title='Sign In', form=form)


@app.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('index'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(username=form.username.data, email=form.email.data)
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        flash('Congratulations, you are now a registered user!')
        return redirect(url_for('login'))
    return render_template('register.html', title='Register', form=form)


# ---------- Профіль: тільки видимі пости (+ репости цього користувача) ----------
@app.route('/user/<username>')
@login_required
def user(username):
    user = db.first_or_404(sa.select(User).where(User.username == username))
    page = request.args.get('page', 1, type=int)
    query = (user.posts.select()
             .where(Post.visible())                  # НОВЕ
             .order_by(Post.timestamp.desc()))
    posts = db.paginate(query, page=page,
                        per_page=app.config['POSTS_PER_PAGE'],
                        error_out=False)
    next_url = url_for('user', username=user.username, page=posts.next_num) \
        if posts.has_next else None
    prev_url = url_for('user', username=user.username, page=posts.prev_num) \
        if posts.has_prev else None
    form = EmptyForm()
    return render_template('user.html', user=user, posts=posts.items,
                           next_url=next_url, prev_url=prev_url, form=form)


@app.route('/edit_profile', methods=['GET', 'POST'])
@login_required
def edit_profile():
    form = EditProfileForm(current_user.username)
    if form.validate_on_submit():
        current_user.username = form.username.data
        current_user.about_me = form.about_me.data
        db.session.commit()
        flash('Your changes have been saved.')
        return redirect(url_for('edit_profile'))
    elif request.method == 'GET':
        form.username.data = current_user.username
        form.about_me.data = current_user.about_me
    return render_template('edit_profile.html', title='Edit Profile',
                           form=form)


@app.route('/follow/<username>', methods=['POST'])
@login_required
def follow(username):
    form = EmptyForm()
    if form.validate_on_submit():
        user = db.session.scalar(
            sa.select(User).where(User.username == username))
        if user is None:
            flash(f'User {username} not found.')
            return redirect(url_for('index'))
        if user == current_user:
            flash('You cannot follow yourself!')
            return redirect(url_for('user', username=username))
        current_user.follow(user)
        db.session.commit()
        flash(f'You are following {username}!')
        return redirect(url_for('user', username=username))
    else:
        return redirect(url_for('index'))


@app.route('/unfollow/<username>', methods=['POST'])
@login_required
def unfollow(username):
    form = EmptyForm()
    if form.validate_on_submit():
        user = db.session.scalar(
            sa.select(User).where(User.username == username))
        if user is None:
            flash(f'User {username} not found.')
            return redirect(url_for('index'))
        if user == current_user:
            flash('You cannot unfollow yourself!')
            return redirect(url_for('user', username=username))
        current_user.unfollow(user)
        db.session.commit()
        flash(f'You are not following {username}.')
        return redirect(url_for('user', username=username))
    else:
        return redirect(url_for('index'))


@app.route('/reset_password_request', methods=['GET', 'POST'])
def reset_password_request():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    form = ResetPasswordRequestForm()
    if form.validate_on_submit():
        user = db.session.scalar(
            sa.select(User).where(User.email == form.email.data))
        if user:
            send_password_reset_email(user)
        flash('Check your email for the instructions to reset your password')
        return redirect(url_for('login'))
    return render_template('reset_password_request.html',
                           title='Reset Password', form=form)


@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    user = User.verify_reset_password_token(token)
    if not user:
        return redirect(url_for('index'))
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        flash('Your password has been reset.')
        return redirect(url_for('login'))
    return render_template('reset_password.html', form=form)


# =====================================================================
#   НОВЕ: ДІЇ З ПОСТАМИ
# =====================================================================

# ---------- Редагувати свій пост ----------
@app.route('/post/<int:id>/edit', methods=['GET', 'POST'])
@login_required
def edit_post(id):
    post = get_own_post(id)
    # Репост не редагується — його можна лише скасувати
    if post.repost_of_id is not None:
        flash("Reposts can't be edited.")
        return redirect_back()
    # Архівний пост спершу треба повернути з архіву
    if post.status == 'archived':
        flash('Restore the post from the archive before editing it.')
        return redirect(url_for('my_posts', kind='archived'))

    form = PostForm()
    if form.validate_on_submit():
        # Запам'ятовуємо, яким пост був ДО змін
        was_visible = post.is_visible()
        was_draft = post.status == 'draft'
        was_waiting = was_draft or post.is_scheduled()

        # Текст змінився → зберігаємо; якщо пост уже бачили інші — ставимо "(edited)"
        if form.post.data != post.body:
            post.body = form.post.data
            if was_visible:
                post.edited_at = utcnow()

        # "Save as draft" → у чернетки (пост зникає зі стрічок)
        if form.draft.data:
            post.status = 'draft'
            db.session.commit()
            flash('Saved as draft.')
            return redirect(url_for('my_posts', kind='drafts'))

        # "Publish"
        post.status = 'published'
        when = parse_publish_at(form)
        if when is not None and when > utcnow():
            post.timestamp = when               # новий час у майбутньому → відкладений
        elif (when is not None and was_waiting) or was_draft:
            post.timestamp = utcnow()           # чернетка / відкладений → публікуємо зараз
        # (уже опублікований пост "заднім числом" не переносимо)
        db.session.commit()

        if post.is_scheduled():
            flash('Your post is scheduled!')
            return redirect(url_for('my_posts', kind='scheduled'))
        flash('Your changes have been saved.')
        return redirect(url_for('user', username=current_user.username))

    elif request.method == 'GET':
        form.post.data = post.body              # заповнюємо поле поточним текстом
    return render_template('edit_post.html', title='Edit Post',
                           form=form, post=post)


# ---------- Видалити свій пост (разом з лайками й репостами) ----------
@app.route('/post/<int:id>/delete', methods=['POST'])
@login_required
def delete_post(id):
    form = EmptyForm()
    if not form.validate_on_submit():           # перевірка CSRF-токена
        return redirect(url_for('index'))
    post = get_own_post(id)
    post.delete_with_dependents()
    db.session.commit()
    flash('Post deleted.')
    return redirect_back()


# ---------- Архівувати / повернути з архіву ----------
@app.route('/post/<int:id>/archive', methods=['POST'])
@login_required
def archive_post(id):
    form = EmptyForm()
    if not form.validate_on_submit():
        return redirect(url_for('index'))
    post = get_own_post(id)
    if post.repost_of_id is not None or post.status == 'draft':
        flash('Only published posts can be archived.')
    elif post.status == 'archived':
        post.status = 'published'
        flash('Post restored from the archive.')
    else:
        post.status = 'archived'
        flash('Post archived. Only you can see it in "My posts".')
    db.session.commit()
    return redirect_back()


# ---------- Лайк / прибрати лайк (один маршрут-перемикач) ----------
@app.route('/post/<int:id>/like', methods=['POST'])
@login_required
def toggle_like(id):
    form = EmptyForm()
    if not form.validate_on_submit():
        return redirect(url_for('index'))
    post = db.get_or_404(Post, id)
    post = post.repost_of or post               # лайк репосту = лайк оригіналу
    if not post.is_visible():
        abort(404)
    if current_user.has_liked(post):
        current_user.unlike(post)
    else:
        current_user.like(post)
    db.session.commit()
    return redirect_back()


# ---------- Репост / скасувати репост ----------
@app.route('/post/<int:id>/repost', methods=['POST'])
@login_required
def toggle_repost(id):
    form = EmptyForm()
    if not form.validate_on_submit():
        return redirect(url_for('index'))
    post = db.get_or_404(Post, id)
    post = post.repost_of or post               # завжди працюємо з оригіналом
    if not post.is_visible():
        abort(404)
    if post.user_id == current_user.id:
        flash("You can't repost your own post.")
    elif current_user.has_reposted(post):
        current_user.unrepost(post)
        flash('Repost removed.')
    else:
        current_user.repost(post)
        flash('Reposted!')
    db.session.commit()
    return redirect_back()


# ---------- Мої пости: чернетки / відкладені / архів ----------
@app.route('/my_posts/<kind>')
@login_required
def my_posts(kind):
    query = current_user.posts.select()
    if kind == 'drafts':
        query = query.where(Post.status == 'draft') \
                     .order_by(Post.timestamp.desc())
    elif kind == 'scheduled':
        query = query.where(Post.status == 'published',
                            Post.timestamp > utcnow()) \
                     .order_by(Post.timestamp.asc())   # найближчі — першими
    elif kind == 'archived':
        query = query.where(Post.status == 'archived') \
                     .order_by(Post.timestamp.desc())
    else:
        abort(404)
    page = request.args.get('page', 1, type=int)
    posts = db.paginate(query, page=page,
                        per_page=app.config['POSTS_PER_PAGE'], error_out=False)
    next_url = url_for('my_posts', kind=kind, page=posts.next_num) \
        if posts.has_next else None
    prev_url = url_for('my_posts', kind=kind, page=posts.prev_num) \
        if posts.has_prev else None
    return render_template('my_posts.html', title='My posts', kind=kind,
                           posts=posts.items, next_url=next_url,
                           prev_url=prev_url)