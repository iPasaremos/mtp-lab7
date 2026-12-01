"""Поведенческие проверки с отдельной временной БД для каждого теста."""

from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from index_search import (
    comparison_without_index, create_search_index, prepare_catalog, query_plan, search,
)
from orm_lab import Author, Book, library_rows, open_library, seed_library
from sqlite_lab import (
    connect, create_database, delete_student, demonstrate_delete,
    seed_students, select_students,
)


ROOT = Path(__file__).resolve().parent


class DatabaseTestCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "учебная.sqlite3"


class SQLiteTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        create_database(self.path)
        seed_students(self.path)

    def test_database_table_and_repeatable_seed(self):
        self.assertTrue(self.path.is_file())
        create_database(self.path)
        seed_students(self.path)
        self.assertEqual(len(select_students(self.path)), 2)

    def test_select_group_and_unknown_group(self):
        rows = select_students(self.path, "221341")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Михальченко Дмитрий Евгеньевич")
        self.assertEqual(select_students(self.path, "нет"), [])

    def test_parameter_does_not_change_query_structure(self):
        self.assertEqual(select_students(self.path, "' OR 1=1 --"), [])
        self.assertEqual(len(select_students(self.path)), 2)

    def test_delete_is_persisted_and_unknown_id_is_harmless(self):
        self.assertEqual(delete_student(self.path, 2), 1)
        self.assertEqual(delete_student(self.path, 2), 0)
        self.assertEqual([row["id"] for row in select_students(self.path)], [1])

    def test_invalid_delete_id_does_not_change_data(self):
        for value in [True, "1", 0, -1, 2 ** 63]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    delete_student(self.path, value)
        self.assertEqual(len(select_students(self.path)), 2)

    def test_demo_deletes_only_its_new_record(self):
        before = select_students(self.path)
        self.assertEqual(demonstrate_delete(self.path), (1, 0))
        self.assertEqual(select_students(self.path), before)

    def test_failed_transaction_rolls_back(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with connect(self.path) as connection:
                connection.execute("DELETE FROM students WHERE id = 2")
                connection.execute(
                    "INSERT INTO students (id, name, group_name) VALUES (?, ?, ?)",
                    (3, "", "221341"),
                )
        self.assertEqual(len(select_students(self.path)), 2)


class ORMTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.engine = open_library(self.path)
        self.addCleanup(self.engine.dispose)
        seed_library(self.engine)

    def test_related_rows_and_join(self):
        rows = library_rows(self.engine)
        self.assertEqual(len(rows), 3)
        self.assertIn(("Капитанская дочка", "Александр Пушкин"), rows)
        with Session(self.engine) as session:
            author = session.scalar(select(Author).where(Author.name == "Александр Пушкин"))
            self.assertEqual(len(author.books), 2)
            self.assertTrue(all(book.author is author for book in author.books))

    def test_repeatable_seed_and_reopening(self):
        seed_library(self.engine)
        self.engine.dispose()
        second = open_library(self.path)
        try:
            seed_library(second)
            with Session(second) as session:
                self.assertEqual(session.scalar(select(func.count()).select_from(Author)), 2)
                self.assertEqual(session.scalar(select(func.count()).select_from(Book)), 3)
        finally:
            second.dispose()

    def test_foreign_key_is_enforced(self):
        with self.assertRaises(IntegrityError):
            with Session(self.engine) as session, session.begin():
                session.add(Book(title="Без автора", author_id=999))
        self.assertEqual(len(library_rows(self.engine)), 3)


class IndexTests(DatabaseTestCase):
    def test_scan_becomes_search_without_changing_results(self):
        with connect(self.path) as connection:
            prepare_catalog(connection)
            before_rows = search(connection, "Книга 05000")
            self.assertTrue(any("SCAN" in line for line in query_plan(connection, "Книга 05000")))
            create_search_index(connection)
            self.assertEqual(search(connection, "Книга 05000"), before_rows)
            self.assertTrue(any("ix_catalog_title" in line and "SEARCH" in line
                                for line in query_plan(connection, "Книга 05000")))

    def test_comparison_does_not_remove_persisted_index(self):
        with connect(self.path) as connection:
            prepare_catalog(connection)
            create_search_index(connection)
        before, after, rows = comparison_without_index(self.path, "Книга 05000")
        self.assertTrue(any("SCAN" in line for line in before))
        self.assertTrue(any("ix_catalog_title" in line for line in after))
        self.assertEqual(rows, [{"id": 5000, "title": "Книга 05000"}])
        with connect(self.path) as connection:
            self.assertTrue(any("ix_catalog_title" in line for line in query_plan(connection, "Книга 05000")))

    def test_repeatable_catalog_and_no_matches(self):
        with connect(self.path) as connection:
            prepare_catalog(connection)
            prepare_catalog(connection)
            create_search_index(connection)
            create_search_index(connection)
            self.assertEqual(connection.execute("SELECT count(*) FROM catalog").fetchone()[0], 10000)
            self.assertEqual(search(connection, "Нет такой книги"), [])
            self.assertEqual(search(connection, "' OR 1=1 --"), [])


class CommandLineTests(DatabaseTestCase):
    def test_all_examples_run_twice_from_another_directory(self):
        for filename, marker in [
            ("sqlite_lab.py", "DELETE временной записи: 1"),
            ("orm_lab.py", "Капитанская дочка — Александр Пушкин"),
            ("index_search.py", "SEARCH catalog USING COVERING INDEX ix_catalog_title"),
        ]:
            path = self.directory / (filename + ".sqlite3")
            for attempt in range(2):
                with self.subTest(filename=filename, attempt=attempt):
                    result = subprocess.run(
                        [sys.executable, "-B", str(ROOT / filename), "--database", str(path)],
                        cwd=self.directory, capture_output=True, text=True, timeout=15,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(marker, result.stdout)
                    self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
