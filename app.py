import sqlite3
import os
from flask import Flask, request, jsonify, send_from_directory, render_template
from werkzeug.utils import secure_filename
from pymongo import MongoClient

app = Flask(__name__)

# Configuration for file uploads
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif'}

# Helper function to check allowed file types
def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

# Connect to MongoDB
mongo_client = MongoClient('mongodb://localhost:27017/')
db = mongo_client['cdms_database']
user_profiles_collection = db['user_profiles']

# Create the SQLite database and table
def init_db():
    conn = sqlite3.connect('app.db')
    cursor = conn.cursor()
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
                        user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        email TEXT NOT NULL)''')
    conn.commit()
    conn.close()

init_db()

# HOME PAGE - SERVES THE HTML UI
@app.route('/')
def home():
    return render_template('index.html')

# ADD A NEW USER
@app.route('/add_user', methods=['POST'])
def add_user():
    data = request.get_json()
    name = data.get('name')
    email = data.get('email')

    conn = sqlite3.connect('app.db')
    cursor = conn.cursor()
    cursor.execute("INSERT INTO users (name, email) VALUES (?, ?)", (name, email))
    
    # Get the automatically generated user_id
    user_id = cursor.lastrowid
    
    conn.commit()
    conn.close()

    # AUTOMATICALLY CREATE AN EMPTY PROFILE IN MONGODB
    empty_profile = {
        "user_id": user_id,
        "name": name,
        "email": email,
        "hobbies": [],
        "address": {}
    }
    user_profiles_collection.insert_one(empty_profile)

    return jsonify({
        "message": "User added successfully!",
        "user_id": user_id,
        "profile_created": True
    }), 201

# GET ALL USERS
@app.route('/get_users', methods=['GET'])
def get_users():
    conn = sqlite3.connect('app.db')
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users")
    users = cursor.fetchall()
    conn.close()

    user_list = []
    for user in users:
        user_list.append({
            'user_id': user[0],
            'name': user[1],
            'email': user[2]
        })

    return jsonify(user_list)

# UPDATE USER (NEW FUNCTION)
@app.route('/update_user/<int:user_id>', methods=['PUT'])
def update_user(user_id):
    try:
        data = request.get_json()
        name = data.get('name')
        email = data.get('email')

        # Update SQLite (Structured Data)
        conn = sqlite3.connect('app.db')
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET name = ?, email = ? WHERE user_id = ?", 
                      (name, email, user_id))
        conn.commit()
        conn.close()

        # Update MongoDB (Semi-Structured Data)
        user_profiles_collection.update_one(
            {"user_id": user_id},
            {"$set": {"name": name, "email": email}}
        )

        return jsonify({
            "message": f"User {user_id} updated successfully!",
            "user_id": user_id
        }), 200

    except Exception as e:
        return jsonify({"error": f"Failed to update user: {str(e)}"}), 500

# ADD A PROFILE (Semi-Structured Data)
@app.route('/add_profile/<int:user_id>', methods=['POST'])
def add_profile(user_id):
    profile_data = request.get_json()
    profile_data['user_id'] = user_id
    result = user_profiles_collection.insert_one(profile_data)
    return jsonify({"message": "Profile added successfully!", "profile_id": str(result.inserted_id)}), 201

# GET A USER'S PROFILE
@app.route('/get_profile/<int:user_id>', methods=['GET'])
def get_profile(user_id):
    profile = user_profiles_collection.find_one({"user_id": user_id})
    if profile:
        profile['_id'] = str(profile['_id'])
        return jsonify(profile)
    else:
        return jsonify({"error": "Profile not found"}), 404

# DELETE USER ENDPOINT
@app.route('/delete_user/<int:user_id>', methods=['DELETE'])
def delete_user(user_id):
    try:
        # Delete from SQLite (Structured Data)
        conn = sqlite3.connect('app.db')
        cursor = conn.cursor()
        cursor.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
        conn.commit()
        conn.close()

        # Delete from MongoDB (Semi-Structured Data)
        result = user_profiles_collection.delete_one({"user_id": user_id})

        # Delete profile picture from filesystem (Unstructured Data)
        extensions = ['.jpg', '.jpeg', '.png', '.gif']
        for ext in extensions:
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], "user_" + str(user_id) + "_profile" + ext)
            if os.path.exists(file_path):
                os.remove(file_path)

        return jsonify({
            "message": "User " + str(user_id) + " deleted successfully from all systems!",
            "sql_deleted": True,
            "mongo_deleted": result.deleted_count > 0
        }), 200

    except Exception as e:
        return jsonify({"error": "Failed to delete user: " + str(e)}), 500

# UPLOAD A PROFILE PICTURE (Unstructured Data)
@app.route('/upload_picture/<int:user_id>', methods=['POST'])
def upload_picture(user_id):
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        file_extension = filename.rsplit('.', 1)[1].lower()
        new_filename = "user_" + str(user_id) + "_profile." + file_extension
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], new_filename))
        return jsonify({"message": "File uploaded successfully!", "filename": new_filename}), 201
    else:
        return jsonify({"error": "File type not allowed"}), 400

# SERVE THE UPLOADED PICTURE
@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

if __name__ == '__main__':
    app.run(debug=True)