import sqlite3
import unittest

from safe_sql_agent.security import (
    SQLSafetyError,
    ResultLimitExceeded,
    execute_read_only,
    validate_read_only_sql,
)
from safe_sql_agent.llm import extract_select_from_response


class SecurityTests(unittest.TestCase):
    def test_extracts_select_from_model_response(self):
        response = "Here is the query:\n```sql\nSELECT name FROM student;\n```"
        self.assertEqual(extract_select_from_response(response), "SELECT name FROM student")

    def test_rejects_model_response_without_select(self):
        with self.assertRaises(SQLSafetyError):
            extract_select_from_response("I will delete the records")

    def test_allows_single_select_statement(self):
        self.assertEqual(
            validate_read_only_sql("SELECT name FROM student;"),
            "SELECT name FROM student",
        )

    def test_rejects_mutating_or_multi_statement_sql(self):
        queries = [
            "INSERT INTO student VALUES ('Mallory', 'DEVOPS', 'A', 1)",
            "UPDATE student SET marks = 1",
            "DELETE FROM student",
            "DROP TABLE student",
            "ALTER TABLE student ADD COLUMN email TEXT",
            "PRAGMA writable_schema = ON",
            "ATTACH DATABASE 'other.db' AS other",
            "SELECT name FROM student; DELETE FROM student",
        ]
        for sql in queries:
            with self.subTest(sql=sql):
                with self.assertRaises(SQLSafetyError):
                    validate_read_only_sql(sql)

    def test_rejects_empty_and_oversized_sql(self):
        with self.assertRaises(SQLSafetyError):
            validate_read_only_sql("   ")
        with self.assertRaises(SQLSafetyError):
            validate_read_only_sql("SELECT 1", max_length=3)

    def test_executes_read_only_query_and_returns_rows(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE student (name TEXT, marks INTEGER)")
        conn.executemany("INSERT INTO student VALUES (?, ?)", [("A", 90), ("B", 80)])
        conn.commit()

        result = execute_read_only(conn, "SELECT name, marks FROM student ORDER BY marks DESC")

        self.assertEqual(result.columns, ["name", "marks"])
        self.assertEqual(result.rows, [("A", 90), ("B", 80)])

    def test_rejects_result_sets_over_the_limit(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE numbers (value INTEGER)")
        conn.executemany("INSERT INTO numbers VALUES (?)", [(1,), (2,), (3,)])
        conn.commit()

        with self.assertRaises(ResultLimitExceeded):
            execute_read_only(conn, "SELECT value FROM numbers", max_rows=2)


if __name__ == "__main__":
    unittest.main()
