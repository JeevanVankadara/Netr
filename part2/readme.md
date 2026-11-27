# Part 2 QuickShelf pipeline

Database initialization is implemented. The crawler is not implemented yet.

Run these commands in PowerShell from the repository root using Python 3.10+:

```powershell
.\.venv\Scripts\python.exe -m pip install -r part2\requirements.txt
.\.venv\Scripts\python.exe -m part2.main
```

This creates `part2/data/quickshelf.db` and all seven tables defined in
`part2/models`. Running it again preserves existing rows and creates any missing
tables. The database location is anchored to the source directory, independent
of the working directory. Generated database files are ignored by Git.

SQLAlchemy models are the schema source; there is no separately maintained
`schema.sql`. Initialization does not migrate existing table definitions. Schema
changes to an existing database will need an explicit migration.

Every connection enables SQLite foreign-key enforcement and waits up to 30 seconds
for database locks. Use `session_scope(engine)` for writes that must commit or
roll back together, such as observations and their checkpoint:

```python
from part2.database import initialize_database, session_scope

engine = initialize_database()
try:
    with session_scope(engine) as session:
        # Add the accepted page, observations and progress in this transaction.
        pass
finally:
    engine.dispose()
```

Run the current tests:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s part2/tests -v
```
