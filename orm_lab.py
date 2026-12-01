"""Повышенное задание №1: две связанные таблицы через SQLAlchemy 2.0."""

import argparse
from pathlib import Path
from typing import List

from sqlalchemy import ForeignKey, String, URL, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


DEFAULT_PATH = Path(__file__).resolve().parent / "data" / "library.sqlite3"


class Base(DeclarativeBase):
    """Общая база декларативных ORM-моделей."""


class Author(Base):
    """Один автор связан с несколькими книгами."""

    __tablename__ = "authors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    books: Mapped[List["Book"]] = relationship(back_populates="author")


class Book(Base):
    """Книга ссылается на существующего автора внешним ключом."""

    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), unique=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("authors.id"), nullable=False)
    author: Mapped[Author] = relationship(back_populates="books")


def open_library(path=DEFAULT_PATH):
    """Создаёт engine и таблицы; включает контроль FK в каждом соединении."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite+pysqlite", database=str(path)))

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    Base.metadata.create_all(engine)
    return engine


def seed_library(engine):
    """Добавляет отсутствующие примеры, не дублируя их при повторном запуске."""
    sample = {
        "Александр Пушкин": ["Капитанская дочка", "Евгений Онегин"],
        "Антон Чехов": ["Вишнёвый сад"],
    }
    with Session(engine) as session, session.begin():
        for author_name, titles in sample.items():
            author = session.scalar(select(Author).where(Author.name == author_name))
            if author is None:
                author = Author(name=author_name)
                session.add(author)
            for title in titles:
                book = session.scalar(select(Book).where(Book.title == title))
                if book is None:
                    author.books.append(Book(title=title))


def library_rows(engine):
    """Читает данные двух таблиц через JOIN ORM-запроса."""
    with Session(engine) as session:
        statement = select(Book.title, Author.name).join(Book.author).order_by(Book.title)
        return [tuple(row) for row in session.execute(statement)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args()
    engine = open_library(args.database)
    try:
        seed_library(engine)
        print("SQLAlchemy: таблицы authors и books; связь один-ко-многим.")
        for title, author_name in library_rows(engine):
            print(f"{title} — {author_name}")
        with Session(engine) as session:
            author = session.scalar(select(Author).where(Author.name == "Александр Пушкин"))
            print(f"Через relationship: у {author.name} книг: {len(author.books)}")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
