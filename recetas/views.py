from django.contrib import messages

from django.http import Http404
from django.shortcuts import redirect, render
#uso un punto para traer un archivo que está en el mismo directorio y traigo las 2 clases
from .services import APIClientError, RecetasAPI, APIAuthError, clear_auth_session, login_api, save_auth_session  
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from .services import SESSION_TOKEN_KEY


#views se encarga de hacer de conexión entre la web y la api. entonces acá tomo cosas de ambas

def _get_api_or_login(request, next_path: str | None = None):
    token = request.session.get(SESSION_TOKEN_KEY)
    if not token:
        target = next_path or request.path
        return None, redirect(f"{reverse('recetas:login')}?next={target}")
    return RecetasAPI(access_token=token), None


def _handle_expired_session(request, next_path: str | None = None):
    clear_auth_session(request)
    messages.warning(request, "Session expired. Please log in again.")
    target = next_path or request.path
    return redirect(f"{reverse('recetas:login')}?next={target}")

#parseo la lista de int. agarra todo lo de la pagina y filtra solo lo int
def _parse_int_list(values: list[str]) -> list[int]:
    list_int: list[int] = []
    for v in values:
        v = v.strip()
        if v.isdigit():
            list_int.append(int(v))
    return list_int


def _parse_str_list(values: list[str]) -> list[str]:
    list_str: list[str] = []
    for v in values:
        for part in v.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in list_str:
                list_str.append(cleaned)
    return list_str


def recipe_list(request):
    category_ids = _parse_int_list(request.GET.getlist("category_id"))
    category_names = _parse_str_list(request.GET.getlist("category"))
    search_query = request.GET.get("q", "").strip()

    api = RecetasAPI()
    categories = []
    recipes = []
    error_message = None

    try:
        categories = api.list_categories() or []
        if search_query:
            data = api.search_recipes(search_query)
        elif category_ids or category_names:
            data = api.list_recipes(
                category_ids=category_ids or None,
                category_names=category_names or None,
            )
        else:
            data = api.list_recipes()

        recipes = data.get("recipes", []) if isinstance(data, dict) else []
    except APIClientError as exc:
        error_message = str(exc)
    finally:
        api.close()

    context = {
        "recipes": recipes,
        "categories": categories,
        "selected_category_ids": category_ids,
        "selected_category_names": category_names,
        "search_query": search_query,
        "error_message": error_message,
    }
    return render(request, "recetas/recipe_list.html", context)

#le paso el dato que necesita que es el id

def recipe_detail(request, recipe_id: int):
    #establezco api = class RecetasAPI() que tiene todas las funciones dentro y la conexion al request
    api = RecetasAPI()
    try:
        #llamo a la funcion recipe_detail que tiene la class RecetasAPI() y le pongo el dato que necesita
        recipe = api.recipe_detail(recipe_id)
        if not recipe:
            raise Http404("Recipe not found.")
        #el return es un render donde se pone request, luego la direccion html (la url de la pagina web) y 
        # luego el context que la informaciòn necesaria para dibujar la página, en este caso un dict con recipe 
        # pero puede ser una variable
        return render(request, "recetas/recipe_detail.html", {"recipe": recipe})
    except APIClientError as exc:
        return render(
            request,
            "recetas/recipe_detail.html",
            {"recipe": None, "error_message": str(exc)},
        )
    finally:
        api.close()

def recipe_delete(request, recipe_id: int):
    if request.method != "POST":
        return redirect("recetas:recipe_detail", recipe_id=recipe_id)

    api, redirect_resp = _get_api_or_login(request, reverse("recetas:recipe_detail", args=[recipe_id]))
    if redirect_resp:
        return redirect_resp

    try:
        deleted = api.delete_recipe(recipe_id)
        if not deleted:
            raise Http404("Recipe not found.")
        messages.success(request, "Recipe erased.")
        return redirect("recetas:recipe_list")
    except APIAuthError:
        return _handle_expired_session(request, reverse("recetas:recipe_detail", args=[recipe_id]))
    except APIClientError as exc:
        messages.error(request, str(exc))
        return redirect("recetas:recipe_detail", recipe_id=recipe_id)
    finally:
        api.close()
        
def recipe_create(request):
    
    api, redirect_resp = _get_api_or_login(request)
    if redirect_resp:
        return redirect_resp
    
    categories: list[dict] = []
    units: list[dict] = []
    error_message: str | None = None

    form_data: dict = {
        "title": "",
        "description": "",
        "instructions": "",
        "prep_time": "",
        "servings": "",
        "category_ids": [],
        "ingredients": [],
    }

    try:
        categories = api.list_categories()
        units = api.list_units()
    except APIClientError as exc:
        error_message = f"Can't load categories or units: {exc}"

    # if == POST se usa porque en la misma web vamos  a agregar los datos, entonces cuando apretamos guardar recién ahi existe un 
    #request.method == POST y se ejecuta los siguiente.

    if request.method == "POST":
        #abajo todas las cosas del formulario del post que hay que recibir
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip() or None
        instructions = request.POST.get("instructions", "").strip()

        prep_raw = request.POST.get("prep_time", "").strip()
        servings_raw = request.POST.get("servings", "").strip()
        prep_time = int(prep_raw) if prep_raw.isdigit() else None
        servings = int(servings_raw) if servings_raw.isdigit() else None

        #aca el auxiluar para parsear la lista de categorias, que vienen ids y/o names. aca se usa getlist en vez de get
        category_ids = _parse_int_list(request.POST.getlist("category_ids"))

        ing_names = request.POST.getlist("ingredient_name")
        ing_quantities = request.POST.getlist("ingredient_quantity")
        ing_units = request.POST.getlist("ingredient_unit_id")
        ing_notes = request.POST.getlist("ingredient_notes")

        ingredients: list[dict] = []
        form_ingredients: list[dict] = []
        
        #parseo de los ingredientes
        for idx, raw_name in enumerate(ing_names):
            name = raw_name.strip()
            if not name:
                continue
            #parseo la cantidad, solo si el indice es menor que los ingredientes totales, es para que no tire error si
            # si se ha seleccionado más ingredientes de los que se han especific
            qty_raw = ing_quantities[idx].strip() if idx < len(ing_quantities) else ""
            unit_raw = ing_units[idx].strip() if idx < len(ing_units) else ""
            note_raw = ing_notes[idx].strip() if idx < len(ing_notes) else ""

            try:
                #convierto en float a la cantidad por las dudas q no lo sea y sino le asignamos None
                quantity = float(qty_raw) if qty_raw else None
            except ValueError:
                quantity = None
                #me aseguro que la id de unidad sea un int. estas cosas son para hacerlo mas robusto y a prueba de errores
            unit_id = int(unit_raw) if unit_raw.isdigit() else None

            ingredients.append(
                {
                    "name": name,
                    "quantity": quantity,
                    "unit_id": unit_id,
                    "notes": note_raw or None,
                    "sort_order": len(ingredients) + 1,
                }
            )
            form_ingredients.append({
                                "name": name,
                                "quantity": qty_raw,
                                "unit_id": unit_raw,
                                "notes": note_raw or "",
                            }
            )
        form_data = {
            "title": title,
            "description": description or "",
            "instructions": instructions,
            "prep_time": prep_raw,
            "servings": servings_raw,
            "category_ids": category_ids,
            "ingredients": form_ingredients,
        }
        if not title or not instructions:
            error_message = "Must have a Title and Instructions."
            
        else:
            payload = {
                "title": title,
                "description": description,
                "instructions": instructions,
                "prep_time": prep_time,
                "servings": servings,
                "category_ids": category_ids,
                "ingredients": ingredients,
            }
            try:
                #recipe_created para a crear la receta mediante create_recipe y va a recivir un dict de la receta desde la api
                recipe_created = api.create_recipe(payload)
                
                messages.success(request, f"¡Recipe '{recipe_created.get('title', title)}' created!")
                
                recipe_id = recipe_created.get("id")
                
                if recipe_id:
                    #como ya se crea la receta, directamente vamos a la web donde se lee la receta con su id
                    #redirect("nombre_app:name de la url", contexto)
                    return redirect("recetas:recipe_detail", recipe_id=recipe_id)
                #y sino directo a la lista de recetas
                return redirect("recetas:recipe_list")
            except APIAuthError:
                
                return _handle_expired_session(request)
            except APIClientError as exc:
                error_message = str(exc)
            finally:
                api.close()
    api.close()
    # Si no se ejecuta el POST se muestra la web con el formulario, si existe un error, carga u muestra el error, sino solo el form

    return render(
        request,
        "recetas/recipe_form.html",
        {
            "categories": categories,
            "units": units,
            "form_data": form_data,
            "error_message": error_message,
        },

    )
    
def recipe_ingredient_search(request):
    api = RecetasAPI()

    #traigo con request.GET.getlist("asfd") la lista de category_id y category_names de la app web
    selected_ingredients = _parse_str_list(request.GET.getlist("selected_ingredient"))
    typed_ingredients = _parse_str_list(request.GET.getlist("typed_ingredient"))
    all_ingredients: list[str] = []
    
    #creo las variables que van a contener la info que devuelve la api
    ingredients_list: list[dict] = []
    recipes: list[dict] = []
    error_message: str | None = None

    
    for term in selected_ingredients + typed_ingredients:
        if term not in all_ingredients:
            all_ingredients.append(term)

    try:
        #traigo la lista de ingredientes de la api
        ingredients_list = api.list_ingredients()
        #si existe un pedido de recetas con categorias llamo a la funcion list_recipes con las cat seleccionadas
        if all_ingredients:
            data = api.list_recipes_ingredient(
                ingredient_names=all_ingredients or None,
            )
        else:
        #sino llamo a la funcion pelada para traer todas las recetas
            data = api.list_recipes_ingredient()
            
        #data es un diccionario con 2 diccionarios: count y recipes, así que tenemos que extraer recipes y convertirlo en lista de dict
        #data.get me permite extraer la clave "recipes" que tiene los dict y sino devuelve una lista vacia
        #pero con el if isinstance primero preguntamos si data es un dict
        #luego en templates voy a iterar con un bucle for sobre recipes

        recipes = data.get("recipes", []) if isinstance(data, dict) else []
        
        
        
        
    except APIClientError as exc:
        error_message = str(exc)
        #luego cerramos la conexión y continuamos con el armado de la web, dibujando lo que trajimos desde la api
    finally:
        api.close()

    #en context los elementos para dibujar la web
    context = {
        "recipes": recipes,
        "ingredients_list": ingredients_list,
        "selected_ingredients": all_ingredients,
        "ingredient_query": ", ".join(all_ingredients),
        "error_message": error_message,
    }
    return render(request, "recetas/recipe_ingredient_search.html", context)

    #le paso el dato que necesita que es el id
    
    
    
    
def recipe_modify(request, recipe_id: int):
    api, redirect_resp = _get_api_or_login(request)
    if redirect_resp:
        return redirect_resp
    
    categories: list[dict] = []
    units: list[dict] = []
    error_message: str | None = None
    recipe_original: dict | None = None
    category_ids: list[int] = []
    ingredients: list[dict] = []
    form_data: dict = {
        "title": "",
        "description": "",
        "instructions": "",
        "prep_time": "",
        "servings": "",
        "category_ids": [],
        "ingredients": [],
    }

    try:
        categories = api.list_categories()
        units = api.list_units()
        recipe_original = api.recipe_detail(recipe_id)
    except APIClientError as exc:
        error_message = f"Can't load categories or units: {exc}"

    # if == POST se usa porque en la misma web vamos  a agregar los datos, entonces cuando apretamos guardar recién ahi existe un 
    #request.method == POST y se ejecuta los siguiente.

    if request.method != "POST" and recipe_original is None and error_message is None:
        raise Http404("Recipe not found.")

    if request.method == "POST":
        #abajo todas las cosas del formulario del post que hay que recibir
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip() or None
        instructions = request.POST.get("instructions", "").strip()

        prep_raw = request.POST.get("prep_time", "").strip()
        servings_raw = request.POST.get("servings", "").strip()
        prep_time = int(prep_raw) if prep_raw.isdigit() else None
        servings = int(servings_raw) if servings_raw.isdigit() else None

        #aca el auxiluar para parsear la lista de categorias, que vienen ids y/o names. aca se usa getlist en vez de get
        category_ids = _parse_int_list(request.POST.getlist("category_ids"))

        ing_names = request.POST.getlist("ingredient_name")
        ing_quantities = request.POST.getlist("ingredient_quantity")
        ing_units = request.POST.getlist("ingredient_unit_id")
        ing_notes = request.POST.getlist("ingredient_notes")

        ingredients: list[dict] = []
        form_ingredients: list[dict] = []
        
        #parseo de los ingredientes
        for idx, raw_name in enumerate(ing_names):
            name = raw_name.strip()
            if not name:
                continue
            #parseo la cantidad, solo si el indice es menor que los ingredientes totales, es para que no tire error si
            # si se ha seleccionado más ingredientes de los que se han especific
            qty_raw_orig = ing_quantities[idx].strip() if idx < len(ing_quantities) else ""
            qty_raw = ""
            if qty_raw_orig:
                try:
                    qty_raw = float(qty_raw_orig.replace(",", "."))
                except ValueError:
                    messages.warning(
                        request,
                        f"'{name}': quantity '{qty_raw_orig}' is not valid or was saved empty.",
                    )
            
            unit_raw = ing_units[idx].strip() if idx < len(ing_units) else ""
            note_raw = ing_notes[idx].strip() if idx < len(ing_notes) else ""

            try:
                #convierto en float a la cantidad por las dudas q no lo sea y sino le asignamos None
                quantity = float(qty_raw) if qty_raw else None
            except ValueError:
                quantity = None
                #me aseguro que la id de unidad sea un int. estas cosas son para hacerlo mas robusto y a prueba de errores
            unit_id = int(unit_raw) if unit_raw.isdigit() else None

            ingredients.append(
                {
                    "name": name,
                    "quantity": quantity,
                    "unit_id": unit_id,
                    "notes": note_raw or None,
                    "sort_order": len(ingredients) + 1,
                }
            )
            form_ingredients.append({
                                "name": name,
                                "quantity": qty_raw,
                                "unit_id": unit_raw,
                                "notes": note_raw or "",
                            }
            )
        form_data = {
            "title": title,
            "description": description or "",
            "instructions": instructions,
            "prep_time": prep_raw,
            "servings": servings_raw,
            "category_ids": category_ids,
            "ingredients": form_ingredients,
        }
        if not title or not instructions:
            error_message = "Must have a Title and Instructions."
            
        else:
            mod_recipe = {
                "title": title,
                "description": description,
                "instructions": instructions,
                "prep_time": prep_time,
                "servings": servings,
                "category_ids": category_ids,
                "ingredients": ingredients,
            }
            try:
                #recipe_created para a crear la receta mediante create_recipe y va a recivir un dict de la receta desde la api
                recipe_modified = api.modify_recipe(recipe_id, mod_recipe)
                if recipe_modified:
                    messages.success(request, f"¡Recipe '{recipe_modified.get('title', title)}' modified!")
                   
                #como ya se crea la receta, directamente vamos a la web donde se lee la receta con su id
                #redirect("nombre_app:name de la url", contexto)
                return redirect("recetas:recipe_detail", recipe_id=recipe_id)
                #y sino directo a la lista de recetas
                #return redirect("recetas:recipe_list")
            except APIAuthError:
                api.close()
                return _handle_expired_session(request)
            except APIClientError as exc:
                error_message = str(exc)

    else:
        if recipe_original:
            for cat in recipe_original.get("categories", []):
                category_ids.append(cat["id"])
            for ing in recipe_original.get("ingredients", []):
                ingredients.append({
                    "name": ing.get("ingredient_name", ""),
                    "quantity": ing.get("quantity") if ing.get("quantity") is not None else "",
                    "unit_id": str(ing["unit_id"]) if ing.get("unit_id") is not None else "",
                    "notes": ing.get("notes") or "",
                })
            form_data = {
                "title": recipe_original.get("title") or "",
                "description": recipe_original.get("description") or "",
                "instructions": recipe_original.get("instructions") or "",
                "prep_time": recipe_original.get("prep_time") if recipe_original.get("prep_time") is not None else "",
                "servings": recipe_original.get("servings") if recipe_original.get("servings") is not None else "",
                "category_ids": category_ids,
                "ingredients": ingredients,
            }
        else:
            raise Http404("Recipe not found.")
    api.close()
    # Si no se ejecuta el POST se muestra la web con el formulario, si existe un error, carga u muestra el error, sino solo el form

    return render(
        request,
        "recetas/recipe_modify.html",
        {
            "categories": categories,
            "units": units,
            "form_data": form_data,
            "error_message": error_message,
            "recipe_original": recipe_original,
            "recipe_id": recipe_id
        },

    )
    
def recipe_import_excel(request):
    MAX_EXCEL_BYTES = 10 * 1024 * 1024  # 10 MB

    if request.method != "POST":
        return redirect("recetas:recipe_list")

    excel_file = request.FILES.get("excel_file")
    if not excel_file:
        messages.error(request, "Choose an Excel File (.xlsx) to import.")
        return redirect("recetas:recipe_list")

    if not excel_file.name.lower().endswith(".xlsx"):
        messages.error(request, "File extension must be .xlsx.")
        return redirect("recetas:recipe_list")

    if excel_file.size is not None and excel_file.size > MAX_EXCEL_BYTES:
        messages.error(request, "File size exceeds the maximum allowed (10mb).")
        return redirect("recetas:recipe_list")

    excel_file.seek(0)
    excel_bytes = excel_file.read()

    if len(excel_bytes) > MAX_EXCEL_BYTES:
        messages.error(request, "File size exceeds the maximum allowed (10mb).")
        return redirect("recetas:recipe_list")

    api, redirect_resp = _get_api_or_login(request)
    if redirect_resp:
        return redirect_resp

    try:
        # 
        result = api.import_recipes_from_excel(excel_file.name, excel_bytes)
        messages.success(
            request,
            f"Import finished: {result.get('imported', 0)} de {result.get('total', 0)} recipes loaded.",
        )
        for warn in result.get("warnings", []):
            messages.warning(request, warn)
        for err in result.get("errors", []):
            messages.error(request, err)
    except APIAuthError:
        return _handle_expired_session(request)
    except APIClientError as exc:
        messages.error(request, str(exc))
    finally:
        api.close()

    return redirect("recetas:recipe_list")

def login_view(request):
    next_url = request.GET.get("next") or request.POST.get("next") or reverse("recetas:recipe_list")
    error_message = None
    email_value = ""

    if request.method == "POST":
        email_value = request.POST.get("email", "").strip()
        password_in = request.POST.get("password_in", "")

        if not email_value or not password_in:
            error_message = "Complete email and password, please."
        else:
            try:
                auth_data = login_api(email_value, password_in)
                save_auth_session(request, auth_data, email_value)
                messages.success(request, "Session started succesfully.")

                if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                    next_url = reverse("recetas:recipe_list")
                return redirect(next_url)
            except APIAuthError as exc:
                error_message = str(exc)

    return render(
        request,
        "recetas/login.html",
        {
            "error_message": error_message,
            "email_value": email_value,
            "next": next_url,
        },
    )


@require_POST
def logout_view(request):
    clear_auth_session(request)
    messages.info(request, "Session closed.")
    return redirect("recetas:recipe_list")