from flask import Flask
from .models import db

def create_app():
    app = Flask(__name__)

    # Configure the app with the correct database URL
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:////app/instance/user.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # Initialize the database
    db.init_app(app)

    # Import the routes (or views) - commented out as routes.py not provided
    # from . import routes
    # app.register_blueprint(routes.bp)

    return app
