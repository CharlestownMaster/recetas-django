from django.urls import path
from . import views

app_name = "recetas"

urlpatterns = [
    path("", views.recipe_list, name="recipe_list"),
    path("recetas/nueva/", views.recipe_create, name="recipe_create"),
    path("recetas/<int:recipe_id>/", views.recipe_detail, name="recipe_detail"),
    path("recetas/ingredient-search/", views.recipe_ingredient_search, name="recipe_ingredient_search"),
    path("recetas/<int:recipe_id>/modify-recipe/", views.recipe_modify, name="recipe_modify"),
    path("recetas/<int:recipe_id>/delete-recipe/", views.recipe_delete, name="recipe_delete"),
    path("recetas/recipe_import_excel/", views.recipe_import_excel, name="recipe_import_excel"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
]

