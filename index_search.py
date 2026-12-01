"""Повышенное задание №4: индекс, поиск и EXPLAIN QUERY PLAN."""

import argparse
from pathlib import Path
import sqlite3

from sqlite_lab import connect


DEFAULT_PATH = Path(__file__).resolve().parent / "data" / "search.sqlite3"


def prepare_catalog(connection):
    """Создаёт каталог с 10000 учебных записей, без удаления прежних данных."""
    connection.execute(
        """CREATE TABLE IF NOT EXISTS catalog (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL
        )"""
    )
    connection.executemany(
        "INSERT INTO catalog (id, title) VALUES (?, ?) ON CONFLICT(id) DO NOTHING",
        ((number, f"Книга {number:05d}") for number in range(1, 10001)),
    )


def search(connection, title):
    """Ищет точное, регистрозависимое совпадение названия."""
    return [dict(row) for row in connection.execute(
        "SELECT id, title FROM catalog WHERE title = ? ORDER BY id", (title,)
    )]


def query_plan(connection, title):
    """Возвращает подробности плана того же запроса, который выполняет поиск."""
    return [row[3] for row in connection.execute(
        "EXPLAIN QUERY PLAN SELECT id, title FROM catalog "
        "WHERE title = ? ORDER BY id", (title,)
    )]


def create_search_index(connection):
    connection.execute("CREATE INDEX IF NOT EXISTS ix_catalog_title ON catalog(title)")


def comparison_without_index(path, title):
    """Сравнивает на копии в памяти, не удаляя индекс из рабочей БД."""
    with connect(path) as source:
        copy = sqlite3.connect(":memory:")
        copy.row_factory = sqlite3.Row
        try:
            source.backup(copy)
            copy.execute("DROP INDEX IF EXISTS ix_catalog_title")
            before_rows = search(copy, title)
            before_plan = query_plan(copy, title)
            create_search_index(copy)
            after_rows = search(copy, title)
            after_plan = query_plan(copy, title)
            assert before_rows == after_rows
            return before_plan, after_plan, after_rows
        finally:
            copy.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--title", default="Книга 05000")
    args = parser.parse_args()
    with connect(args.database) as connection:
        prepare_catalog(connection)
        create_search_index(connection)
    before, after, rows = comparison_without_index(args.database, args.title)
    print("До создания индекса (на копии):", "; ".join(before))
    print("После создания индекса:", "; ".join(after))
    print("Результат точного поиска:", rows)


if __name__ == "__main__":
    main()
