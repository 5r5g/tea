from flask import Flask
from threading import Thread

app = Flask('')

@app.route('/')
def home():
    return """
    <html>
        <head><title>Lost's Resort Bot</title></head>
        <body style="font-family: Arial; text-align: center; padding: 50px;">
            <h1>🏀 Lost's Resort Bot</h1>
            <p>Bot is running and online!</p>
            <p>Status: <span style="color: green;">● Active</span></p>
        </body>
    </html>
    """

def run():
    app.run(host='0.0.0.0', port=8080)

def keep_alive():
    t = Thread(target=run)
    t.start()
