"""GreenLeaf Grocers: Inventory & Sales Management System. Run with:  python app.py"""
import os
from flask import Flask
import database
import routes


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-before-real-use"),
        DATABASE=os.path.join(app.root_path, "greenleaf.db"),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    database.init_app(app)
    app.register_blueprint(routes.bp)

    @app.template_filter("money")
    def money(value):
        return f"₹{float(value or 0):,.2f}"

    return app


if __name__ == "__main__":
    create_app().run(debug=True)
