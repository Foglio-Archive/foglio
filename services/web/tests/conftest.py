import os

# In-memory DB for tests; must be set before app modules are imported.
os.environ["DATABASE_URL"] = "sqlite://"
