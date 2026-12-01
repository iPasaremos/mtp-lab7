"""Средние задания №1, №3, №5: SQLite, SELECT и DELETE."""

import argparse
from contextlib import contextmanager
from pathlib import Path
import sqlite3


DEFAULT_PATH = Path(__file__).resolve().parent / "data" / "students.sqlite3"


@contextmanager
def connect(path=DEFAULT_PATH):
    """Открывает локальную БД; транзакция завершается до закрытия соединения."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def create_database(path=DEFAULT_PATH):
    """Создаёт SQLite-файл и таблицу без удаления существующих записей."""
    with connect(path) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL CHECK (length(trim(name)) > 0),
                group_name TEXT NOT NULL CHECK (length(trim(group_name)) > 0)
            )"""
        )


def seed_students(path=DEFAULT_PATH):
    """Добавляет только отсутствующие учебные записи; повторяемо."""
    with connect(path) as connection:
        connection.executemany(
            "INSERT INTO students (id, name, group_name) VALUES (?, ?, ?) "
            "ON CONFLICT(id) DO NOTHING",
            [(1, "Михальченко Дмитрий Евгеньевич", "221341"),
             (2, "Учебный студент", "221342")],
        )


def select_students(path=DEFAULT_PATH, group=None):
    """Выбирает все записи или записи группы с параметром запроса."""
    with connect(path) as connection:
        if group is None:
            rows = connection.execute(
                "SELECT id, name, group_name FROM students ORDER BY id"
            )
        else:
            rows = connection.execute(
                "SELECT id, name, group_name FROM students "
                "WHERE group_name = ? ORDER BY id", (group,)
            )
        return [dict(row) for row in rows]


def delete_student(path, student_id):
    """Удаляет по первичному ключу; возвращает число удалённых записей."""
    if isinstance(student_id, bool) or not isinstance(student_id, int):
        raise ValueError("id должен быть целым числом.")
    if not 1 <= student_id <= 2 ** 63 - 1:
        raise ValueError("id должен быть положительным целым SQLite INTEGER.")
    with connect(path) as connection:
        cursor = connection.execute("DELETE FROM students WHERE id = ?", (student_id,))
        return cursor.rowcount


def demonstrate_delete(path):
    """Удаляет только отдельную демонстрационную запись с новым id."""
    with connect(path) as connection:
        cursor = connection.execute(
            "INSERT INTO students (name, group_name) VALUES (?, ?)",
            ("Временная запись для DELETE", "DEMO"),
        )
        student_id = cursor.lastrowid
    deleted = delete_student(path, student_id)
    missing = delete_student(path, student_id)
    return deleted, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_PATH)
    args = parser.parse_args()
    create_database(args.database)
    seed_students(args.database)
    with connect(args.database) as connection:
        count = connection.execute("SELECT count(*) FROM students").fetchone()[0]
    print("БД:", args.database)
    print("Таблица students создана; учебных записей:", count)
    print("SELECT всех студентов:", select_students(args.database))
    print("SELECT группы 221341:", select_students(args.database, "221341"))
    deleted, missing = demonstrate_delete(args.database)
    print("DELETE временной записи:", deleted)
    print("Повторный DELETE того же id:", missing)
    print("Остались исходные студенты:", len(select_students(args.database)))


if __name__ == "__main__":
    main()
