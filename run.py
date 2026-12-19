# -*- coding: utf-8 -*-
# اجرای همزمان ربات و وب‌سرور مینی‌اپ (برای Render)
import os
import threading
from http.server import ThreadingHTTPServer

import server
import main as bot

PORT = int(os.environ.get("PORT", "8080"))


def run_web():
    httpd = ThreadingHTTPServer(("0.0.0.0", PORT), server.Handler)
    print(f"سرور مینی‌اپ روی پورت {PORT}")
    httpd.serve_forever()


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    bot.main()
