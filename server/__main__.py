"""Start the server: python -m server"""

import uvicorn

from .app import create_app
from .config import HOST, PORT

if __name__ == "__main__":
    uvicorn.run(create_app(), host=HOST, port=PORT)
