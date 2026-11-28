import os
# Тести працюють з окремою базою В ПАМ'ЯТІ, а не з твоєю app.db,
# щоб не зіпсувати справжні дані. Має бути ДО імпорту app!
os.environ['DATABASE_URL'] = 'sqlite://'

from datetime import datetime, timezone, timedelta
import unittest                                  # вбудований у Python модуль для тестів
from app import app, db
from app.models import User, Post

from app.models import User, Post, likes
import sqlalchemy as sa


class UserModelCase(unittest.TestCase):

    # ---------- Виконується ПЕРЕД кожним тестом ----------
    def setUp(self):
        self.app_context = app.app_context()     # "вмикаємо" застосунок
        self.app_context.push()
        db.create_all()                          # створюємо порожні таблиці

    # ---------- Виконується ПІСЛЯ кожного тесту ----------
    def tearDown(self):
        db.session.remove()
        db.drop_all()                            # видаляємо всі таблиці
        self.app_context.pop()

    # ---------- Тест 1: паролі ----------
    def test_password_hashing(self):
        u = User(username='susan', email='susan@example.com')
        u.set_password('cat')
        self.assertFalse(u.check_password('dog'))   # неправильний пароль → False
        self.assertTrue(u.check_password('cat'))    # правильний → True

    # ---------- Тест 2: аватарка ----------
    def test_avatar(self):
        u = User(username='john', email='john@example.com')
        # для цього email посилання завжди однакове
        self.assertEqual(u.avatar(128), ('https://www.gravatar.com/avatar/'
                                         'd4c74594d841139328695756648b6bd6'
                                         '?d=identicon&s=128'))

    # ---------- Тест 3: підписка і відписка ----------
    def test_follow(self):
        u1 = User(username='john', email='john@example.com')
        u2 = User(username='susan', email='susan@example.com')
        db.session.add(u1)
        db.session.add(u2)
        db.session.commit()
        # спочатку ніхто ні на кого не підписаний
        following = db.session.scalars(u1.following.select()).all()
        followers = db.session.scalars(u2.followers.select()).all()
        self.assertEqual(following, [])
        self.assertEqual(followers, [])

        # john підписується на susan
        u1.follow(u2)
        db.session.commit()
        self.assertTrue(u1.is_following(u2))
        self.assertEqual(u1.following_count(), 1)
        self.assertEqual(u2.followers_count(), 1)
        u1_following = db.session.scalars(u1.following.select()).all()
        u2_followers = db.session.scalars(u2.followers.select()).all()
        self.assertEqual(u1_following[0].username, 'susan')
        self.assertEqual(u2_followers[0].username, 'john')

        # john відписується
        u1.unfollow(u2)
        db.session.commit()
        self.assertFalse(u1.is_following(u2))
        self.assertEqual(u1.following_count(), 0)
        self.assertEqual(u2.followers_count(), 0)

    # ---------- Тест 4: стрічка постів ----------
    def test_follow_posts(self):
        # четверо користувачів
        u1 = User(username='john', email='john@example.com')
        u2 = User(username='susan', email='susan@example.com')
        u3 = User(username='mary', email='mary@example.com')
        u4 = User(username='david', email='david@example.com')
        db.session.add_all([u1, u2, u3, u4])

        # create four posts (у МИНУЛОМУ — майбутні тепер вважаються відкладеними)
        now = datetime.now(timezone.utc)
        p1 = Post(body="post from john", author=u1,
                  timestamp=now - timedelta(seconds=4))
        p2 = Post(body="post from susan", author=u2,
                  timestamp=now - timedelta(seconds=1))
        p3 = Post(body="post from mary", author=u3,
                  timestamp=now - timedelta(seconds=2))
        p4 = Post(body="post from david", author=u4,
                  timestamp=now - timedelta(seconds=3))

        # підписки
        u1.follow(u2)  # john → susan
        u1.follow(u4)  # john → david
        u2.follow(u3)  # susan → mary
        u3.follow(u4)  # mary → david
        db.session.commit()

        # перевіряємо стрічку кожного (новіші — першими)
        f1 = db.session.scalars(u1.following_posts()).all()
        f2 = db.session.scalars(u2.following_posts()).all()
        f3 = db.session.scalars(u3.following_posts()).all()
        f4 = db.session.scalars(u4.following_posts()).all()
        self.assertEqual(f1, [p2, p4, p1])   # john: susan, david, свій
        self.assertEqual(f2, [p2, p3])       # susan: свій, mary
        self.assertEqual(f3, [p3, p4])       # mary: свій, david
        self.assertEqual(f4, [p4])           # david: тільки свій

    # ---------- НОВЕ: лайки ----------
    def test_likes(self):
        u1 = User(username='john', email='john@example.com')
        u2 = User(username='susan', email='susan@example.com')
        p = Post(body='hello', author=u2,
                 timestamp=datetime.now(timezone.utc) - timedelta(minutes=1))
        db.session.add_all([u1, u2, p])
        db.session.commit()

        self.assertFalse(u1.has_liked(p))
        u1.like(p)
        db.session.commit()
        self.assertTrue(u1.has_liked(p))
        self.assertEqual(p.likes_count(), 1)

        u1.unlike(p)
        db.session.commit()
        self.assertEqual(p.likes_count(), 0)

    # ---------- НОВЕ: чернетки, відкладені, архів не потрапляють у стрічку ----------
    def test_hidden_posts(self):
        u = User(username='john', email='john@example.com')
        now = datetime.now(timezone.utc)
        p1 = Post(body='published', author=u, timestamp=now - timedelta(minutes=1))
        p2 = Post(body='draft', author=u, status='draft')
        p3 = Post(body='scheduled', author=u, timestamp=now + timedelta(hours=1))
        p4 = Post(body='archived', author=u, status='archived')
        db.session.add_all([u, p1, p2, p3, p4])
        db.session.commit()

        feed = db.session.scalars(u.following_posts()).all()
        self.assertEqual(feed, [p1])          # видно тільки опублікований
        self.assertTrue(p3.is_scheduled())
        self.assertFalse(p3.is_visible())

    # ---------- НОВЕ: репост і видалення з усім пов'язаним ----------
    def test_repost_and_delete(self):
        u1 = User(username='john', email='john@example.com')
        u2 = User(username='susan', email='susan@example.com')
        p = Post(body='original', author=u1,
                 timestamp=datetime.now(timezone.utc) - timedelta(minutes=1))
        db.session.add_all([u1, u2, p])
        db.session.commit()

        self.assertIsNone(u1.repost(p))       # свій пост репостнути не можна
        u2.repost(p)
        u2.like(p)
        db.session.commit()
        self.assertTrue(u2.has_reposted(p))
        self.assertEqual(p.reposts_count(), 1)

        # Видаляємо оригінал → зникають і репост, і лайк
        p.delete_with_dependents()
        db.session.commit()
        self.assertEqual(db.session.scalars(sa.select(Post)).all(), [])
        self.assertEqual(
            db.session.scalar(sa.select(sa.func.count()).select_from(likes)), 0)

# Запуск тестів, якщо файл запущено напряму: python tests.py
if __name__ == '__main__':
    unittest.main(verbosity=2)