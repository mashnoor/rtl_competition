from pony.orm import Database, Required, PrimaryKey, db_session
from datetime import datetime

db = Database()

class User(db.Entity):
    _table_ = 'users'
    id = PrimaryKey(int, auto=True)
    full_name = Required(str)
    username = Required(str, unique=True)
    password_hash = Required(str)
    created_at = Required(datetime, default=datetime.now)

def init_db(db_file='data/competition.db'):
    """Initialize the database"""
    db.bind(provider='sqlite', filename=db_file, create_db=True)
    db.generate_mapping(create_tables=True)

