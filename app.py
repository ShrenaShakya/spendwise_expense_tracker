from flask import Flask, jsonify

#initialize flask application
app = Flask(__name__)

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
