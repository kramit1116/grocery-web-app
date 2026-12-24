from core import app

import config
import models
import api
import routes
import sample

if __name__ == '__main__':
    app.run(debug=True)
