from core import app

import config
import models
import security
import api
import routes
import sample
import demo

if __name__ == '__main__':
    app.run(debug=True)
