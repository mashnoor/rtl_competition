# Competition Web Portal

A Flask-based web portal with user authentication, registration, and session management.

## Features

- User Registration with validation
- User Login with bcrypt password hashing
- Session management
- Protected dashboard
- User name display in navbar
- Logout functionality
- SQLite database with PonyORM
- Bootstrap UI
- Docker support

## Installation

### Local Development

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Run the application:
```bash
python app.py
```

3. Access the portal at `http://localhost:5000`

### Docker

1. Build and run with Docker Compose:
```bash
docker-compose up --build
```

2. Access the portal at `http://localhost:5000`

Alternatively, build and run manually:
```bash
docker build -t competition-portal .
docker run -p 5000:5000 competition-portal
```

## Database

The application uses SQLite database (`competition.db`) to store user information. The database is automatically created on first run.

### User Model
- `id`: Primary key (auto-increment)
- `full_name`: User's full name
- `username`: Unique username
- `password_hash`: Bcrypt hashed password
- `created_at`: Registration timestamp

## Security

- Passwords are hashed using bcrypt
- Session-based authentication
- Form validation on registration
- Password minimum length: 6 characters
- Username minimum length: 3 characters

## Routes

- `/` - Home (redirects to dashboard or login)
- `/register` - User registration page
- `/login` - User login page
- `/logout` - Logout and clear session
- `/dashboard` - Protected dashboard (requires login)

## Environment Variables

- `SECRET_KEY`: Flask secret key for sessions (set in production)

## Notes

- Change the SECRET_KEY in production
- Database file is excluded from Git (see .gitignore)
- Docker volume persists database data

