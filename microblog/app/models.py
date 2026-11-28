from datetime import datetime, timezone
from hashlib import md5
from time import time
from typing import Optional
import sqlalchemy as sa
import sqlalchemy.orm as so
import jwt
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import UserMixin
from app import app, db, login


# =====================================================================
#   ДОПОМІЖНІ ФУНКЦІЇ ДЛЯ ЧАСУ (усе зберігаємо в UTC)
# =====================================================================

# Поточний час в UTC
def utcnow():
    return datetime.now(timezone.utc)


# SQLite повертає час БЕЗ часового поясу, а нові об'єкти мають пояс.
# Порівнювати їх між собою не можна, тому приводимо до одного вигляду (UTC з поясом).
def as_utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# =====================================================================
#   ДОПОМІЖНІ ТАБЛИЦІ
# =====================================================================

# ---------- Підписки: хто (follower) на кого (followed) ----------
followers = sa.Table(
    'followers',
    db.metadata,
    sa.Column('follower_id', sa.Integer, sa.ForeignKey('user.id'),
              primary_key=True),
    sa.Column('followed_id', sa.Integer, sa.ForeignKey('user.id'),
              primary_key=True)
)

# ---------- НОВЕ: лайки — хто (user_id) лайкнув який пост (post_id) ----------
# Пара (user_id, post_id) — ключ, тож лайкнути двічі один пост неможливо
likes = sa.Table(
    'likes',
    db.metadata,
    sa.Column('user_id', sa.Integer, sa.ForeignKey('user.id'),
              primary_key=True),
    sa.Column('post_id', sa.Integer, sa.ForeignKey('post.id'),
              primary_key=True)
)


# =====================================================================
#   КОРИСТУВАЧ
# =====================================================================
class User(UserMixin, db.Model):
    # --- Колонки ---
    id: so.Mapped[int] = so.mapped_column(primary_key=True)
    username: so.Mapped[str] = so.mapped_column(sa.String(64), index=True,
                                                unique=True)
    email: so.Mapped[str] = so.mapped_column(sa.String(120), index=True,
                                             unique=True)
    password_hash: so.Mapped[Optional[str]] = so.mapped_column(sa.String(256))
    about_me: so.Mapped[Optional[str]] = so.mapped_column(sa.String(140))
    last_seen: so.Mapped[Optional[datetime]] = so.mapped_column(
        default=lambda: datetime.now(timezone.utc))

    # --- Зв'язки ---
    posts: so.WriteOnlyMapped['Post'] = so.relationship(
        back_populates='author')
    following: so.WriteOnlyMapped['User'] = so.relationship(
        secondary=followers, primaryjoin=(followers.c.follower_id == id),
        secondaryjoin=(followers.c.followed_id == id),
        back_populates='followers')
    followers: so.WriteOnlyMapped['User'] = so.relationship(
        secondary=followers, primaryjoin=(followers.c.followed_id == id),
        secondaryjoin=(followers.c.follower_id == id),
        back_populates='following')
    # НОВЕ: пости, які лайкнув цей користувач (через таблицю likes)
    liked_posts: so.WriteOnlyMapped['Post'] = so.relationship(
        secondary=likes, back_populates='likers')

    def __repr__(self):
        return '<User {}>'.format(self.username)

    # --- Паролі ---
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    # --- Аватарка ---
    def avatar(self, size):
        digest = md5(self.email.lower().encode('utf-8')).hexdigest()
        return f'https://www.gravatar.com/avatar/{digest}?d=identicon&s={size}'

    # --- Токен для скидання пароля ---
    def get_reset_password_token(self, expires_in=600):
        return jwt.encode(
            {'reset_password': self.id, 'exp': time() + expires_in},
            app.config['SECRET_KEY'], algorithm='HS256')

    @staticmethod
    def verify_reset_password_token(token):
        try:
            id = jwt.decode(token, app.config['SECRET_KEY'],
                            algorithms=['HS256'])['reset_password']
        except:
            return
        return db.session.get(User, id)

    # --- Підписки ---
    def follow(self, user):
        if not self.is_following(user):
            self.following.add(user)

    def unfollow(self, user):
        if self.is_following(user):
            self.following.remove(user)

    def is_following(self, user):
        query = self.following.select().where(User.id == user.id)
        return db.session.scalar(query) is not None

    def followers_count(self):
        query = sa.select(sa.func.count()).select_from(
            self.followers.select().subquery())
        return db.session.scalar(query)

    def following_count(self):
        query = sa.select(sa.func.count()).select_from(
            self.following.select().subquery())
        return db.session.scalar(query)

    # ---------- НОВЕ: лайки ----------
    def like(self, post):
        if not self.has_liked(post):
            self.liked_posts.add(post)

    def unlike(self, post):
        if self.has_liked(post):
            self.liked_posts.remove(post)

    # Чи лайкнув я цей пост? → True / False
    def has_liked(self, post):
        query = self.liked_posts.select().where(Post.id == post.id)
        return db.session.scalar(query) is not None

    # ---------- НОВЕ: репости ----------
    # Чи репостнув я цей пост? (репост репосту = репост оригіналу)
    def has_reposted(self, post):
        original = post.repost_of or post
        query = self.posts.select().where(Post.repost_of_id == original.id)
        return db.session.scalar(query) is not None

    # Зробити репост (свій пост репостнути не можна, двічі — теж)
    def repost(self, post):
        original = post.repost_of or post
        if original.user_id == self.id or self.has_reposted(original):
            return None
        new_repost = Post(body='', author=self, repost_of=original,
                          status='published')
        db.session.add(new_repost)
        return new_repost

    # Скасувати репост (видаляємо пост-репост)
    def unrepost(self, post):
        original = post.repost_of or post
        my_repost = db.session.scalar(
            self.posts.select().where(Post.repost_of_id == original.id))
        if my_repost is not None:
            my_repost.delete_with_dependents()

    # ---------- Стрічка: пости тих, на кого я підписана + мої ----------
    def following_posts(self):
        Author = so.aliased(User)
        Follower = so.aliased(User)
        return (
            sa.select(Post)
            .join(Post.author.of_type(Author))
            .join(Author.followers.of_type(Follower), isouter=True)
            .where(sa.or_(
                Follower.id == self.id,
                Author.id == self.id,
            ))
            .where(Post.visible())          # НОВЕ: без чернеток, архіву і майбутніх
            .group_by(Post)
            .order_by(Post.timestamp.desc())
        )


# ---------- Як Flask-Login дістає користувача ----------
@login.user_loader
def load_user(id):
    return db.session.get(User, int(id))


# =====================================================================
#   ПОСТ
# =====================================================================
class Post(db.Model):
    # --- Колонки ---
    id: so.Mapped[int] = so.mapped_column(primary_key=True)
    body: so.Mapped[str] = so.mapped_column(sa.String(140))
    # Час публікації (для відкладених постів — у майбутньому)
    timestamp: so.Mapped[datetime] = so.mapped_column(
        index=True, default=lambda: datetime.now(timezone.utc))
    user_id: so.Mapped[int] = so.mapped_column(sa.ForeignKey(User.id),
                                               index=True)

    # НОВЕ: стан поста: 'published' | 'draft' | 'archived'
    # server_default потрібен, щоб старі пости в базі отримали 'published'
    status: so.Mapped[str] = so.mapped_column(
        sa.String(20), index=True, default='published',
        server_default='published')

    # НОВЕ: коли пост відредагували (None — не редагували)
    edited_at: so.Mapped[Optional[datetime]] = so.mapped_column()

    # НОВЕ: якщо це репост — id оригінального поста, інакше None.
    # Ім'я зв'язку (name=...) потрібне, щоб міграція в SQLite пройшла без помилок
    repost_of_id: so.Mapped[Optional[int]] = so.mapped_column(
        sa.ForeignKey('post.id', name='fk_post_repost_of_id'), index=True)

    # --- Зв'язки ---
    author: so.Mapped[User] = so.relationship(back_populates='posts')

    # НОВЕ: оригінал (для репосту) → post.repost_of
    repost_of: so.Mapped[Optional['Post']] = so.relationship(
        remote_side='Post.id', back_populates='reposts')
    # НОВЕ: усі репости цього поста → post.reposts
    # passive_deletes=True: при видаленні не чіпати їх автоматично (видаляємо самі)
    reposts: so.WriteOnlyMapped['Post'] = so.relationship(
        back_populates='repost_of', passive_deletes=True)
    # НОВЕ: хто лайкнув → post.likers
    likers: so.WriteOnlyMapped['User'] = so.relationship(
        secondary=likes, back_populates='liked_posts', passive_deletes=True)

    def __repr__(self):
        return '<Post {}>'.format(self.body)

    # ---------- НОВЕ: умова для запитів "пост видно всім" ----------
    # Опублікований І його час уже настав
    @staticmethod
    def visible():
        return sa.and_(Post.status == 'published', Post.timestamp <= utcnow())

    # Те саме, але для одного поста в Python/шаблоні
    def is_visible(self):
        return self.status == 'published' and as_utc(self.timestamp) <= utcnow()

    # Відкладений: опублікований, але час ще не настав
    def is_scheduled(self):
        return self.status == 'published' and as_utc(self.timestamp) > utcnow()

    # Кількість лайків
    def likes_count(self):
        query = sa.select(sa.func.count()).select_from(
            self.likers.select().subquery())
        return db.session.scalar(query)

    # Кількість репостів
    def reposts_count(self):
        query = sa.select(sa.func.count()).select_from(
            self.reposts.select().subquery())
        return db.session.scalar(query)

    # ---------- НОВЕ: видалити пост разом із його лайками й репостами ----------
    # (SQLite сам цього не робить, тому прибираємо вручну)
    def delete_with_dependents(self):
        # 1) лайки цього поста
        db.session.execute(sa.delete(likes).where(likes.c.post_id == self.id))
        # 2) репости цього поста (і їхні лайки)
        for r in db.session.scalars(self.reposts.select()).all():
            db.session.execute(sa.delete(likes).where(likes.c.post_id == r.id))
            db.session.delete(r)
        # 3) сам пост
        db.session.delete(self)