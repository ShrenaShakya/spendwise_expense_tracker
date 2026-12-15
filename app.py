from flask import Flask, jsonify
from config import Config
from db import init_db
import auth
import api


#initialize flask application
app = Flask(__name__)

#load configuration
app.config.from_object(Config)

#register authentication routes
app.register_blueprint(auth.bp)
app.register_blueprint(api.bp)

#initialize database
init_db()

#Home route
@app.get('/')
def home():
    return jsonify({
        "message": "Welcome to SpendWise",
        "status": "success"
    })

#health check route
@app.get('/api/health')
def health():
    return jsonify({
        "status":"healthy",
        "application":"SpendWise"
    })

#run flask development server
if __name__ == "__main__":
    app.run(debug=True)
