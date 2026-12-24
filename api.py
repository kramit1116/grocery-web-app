from flask_restful import Resource,Api
from models import Category
from core import app

api = Api(app)
class CategoryRe(Resource):
    def get(self):
        categories = Category.query.filter_by(removed=False).order_by(Category.id).all()
        return   {'categories' : [ {'id':category.id, 'category':category.name} for category in categories]}

api.add_resource(CategoryRe,'/api/categories')
