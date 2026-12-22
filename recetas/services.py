from django.conf import settings
import requests
import openpyxl




FASTAPI_BASE_URL = getattr(settings, 'FASTAPI_BASE_URL', 'http://127.0.0.1:8000')
API_TIMEOUT = getattr(settings, 'API_TIMEOUT', 10)
SESSION_TOKEN_KEY = "api_access_token"
SESSION_USER_ID_KEY = "api_user_id"
SESSION_USER_EMAIL_KEY = "api_user_email"
SESSION_USERNAME_KEY = "api_username"


class APIClientError(Exception):
    pass

class APIAuthError(Exception):
    """Error at authentication with the API."""
    
    #voy a llamar al post del login y return el dict con el token , el email y el user id
def login_api(email:str, password_in: str, timeout: float = 10.0 ) -> dict:
    
    url = f"{FASTAPI_BASE_URL}/users/login/"
    try:
        resp = requests.post(url, json={"email":email.strip(), "password_in": password_in}, timeout=API_TIMEOUT )
        
    except requests.RequestException as exc:
        raise APIAuthError(f"Unnable to connect to API: {exc}") from exc

    if resp.status_code in (401, 403):
        raise APIAuthError("Wrong credentials provided.")

    if not resp.ok:
        raise APIAuthError(f"Error at login (HTTP {resp.status_code}).")

    data = resp.json()
    if not data.get("access_token"):
        raise APIAuthError("API didn't return access token")
    return data    

def save_auth_session(request, auth_data: dict, email: str) -> None:
    request.session[SESSION_TOKEN_KEY] = auth_data["access_token"]
    request.session[SESSION_USER_ID_KEY] = auth_data.get("user_id")
    request.session[SESSION_USER_EMAIL_KEY] = email.strip()
    request.session[SESSION_USERNAME_KEY] = auth_data.get("username")
    request.session.modified = True


def clear_auth_session(request) -> None:
    for key in (SESSION_TOKEN_KEY, SESSION_USER_ID_KEY, SESSION_USER_EMAIL_KEY, SESSION_USERNAME_KEY):
        request.session.pop(key, None)
    request.session.modified = True


def get_auth_headers(request) -> dict[str, str]:
    token = request.session.get(SESSION_TOKEN_KEY)
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}



class RecetasAPI:
    def __init__(self, access_token: str | None = None):
        #self.base_url = settings.FASTAPI_BASE_URL
        self.base_url = getattr(settings, 'FASTAPI_BASE_URL')
        #self.api_token = settings.API_TOKEN
        #self.base_url = (FASTAPI_BASE_URL or settings.FASTAPI_BASE_URL).rstrip("/")
        self.timeout = getattr(settings, 'API_TIMEOUT', 10)
        self.session = requests.Session()
        if access_token:
            self.session.headers.update({"Authorization": f"Bearer {access_token}"})
        
    def _check_auth(self, resp: requests.Response) -> None:
        if resp.status_code == 401:
            raise APIAuthError("Session expired. Try logging in again.")    
        
    def list_recipes(self, category_ids: list[int] | None = None, category_names: list[str] | None = None) -> dict:
        url = f"{self.base_url}/recipes/category/"
        body_data:dict = {}
        if category_ids:
            body_data["category_ids"] = category_ids
        if category_names:
            body_data["category_names"] = category_names

        try:
            #en esta ocasion hicimos self.session ? requests.Session(). instaciamos la session de requests para que sea de la clase
            resp = self.session.post(url, json=body_data, timeout=self.timeout)
            resp.raise_for_status()
            #lo traigo como un json pero lo paso a dict con el metodo .json()
            return resp.json()
        
        except requests.RequestException as exc:
            raise APIClientError(f"Error at getting recipes: {exc}") from exc
    
    
    def recipe_detail(self, recipe_id: int) -> dict | None:
        url = f"{self.base_url}/recipes/{recipe_id}/"
        try:
            resp = self.session.get(url, timeout=self.timeout)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            raise APIClientError(f"Error at getting recipe detail for {recipe_id}: {exc}") from exc

    def create_recipe(self, body_data: dict) -> dict | None:
        url = f"{self.base_url}/recipes/"
        try:
            resp = self.session.post(url, json=body_data, timeout=self.timeout)
            self._check_auth(resp)
            resp.raise_for_status()
            return resp.json()
        
        except requests.RequestException as exc:
            raise APIClientError(f"Error at creating recipe: {exc}") from exc

    def modify_recipe(self, recipe_id, body_data: dict) -> dict | None:
        url = f"{self.base_url}/recipes/{recipe_id}/"
        try:
            resp = self.session.put(url, json=body_data, timeout=self.timeout)
            self._check_auth(resp)
            resp.raise_for_status()
            return resp.json()
        
        except requests.RequestException as exc:
            raise APIClientError(f"Error at modifying recipe: {exc}") from exc

    def delete_recipe(self, recipe_id:int):
        url = f"{self.base_url}/recipes/{recipe_id}/"
        try:
            resp = self.session.delete(url, timeout=self.timeout)
            self._check_auth(resp)
            resp.raise_for_status()
            return True if resp.status_code == 204 else False
        
        except requests.RequestException as exc:
            raise APIClientError(f"Error at deleting recipe: {exc}") from exc
         
    def list_categories(self) -> list[dict]:
        url = f"{self.base_url}/categories/"
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json().get("categories", [])
                    
        except requests.RequestException as exc:
            raise APIClientError(f"Error at getting list of categories: {exc}") from exc

    def list_units(self) -> list[dict]:
        try:
            resp = self.session.get(f"{self.base_url}/units/", timeout=self.timeout)
            resp.raise_for_status()
            return resp.json().get("units", [])
        except requests.RequestException as exc:
            raise APIClientError(f"Failed to get units: {exc}") from exc
        
    def list_ingredients(self) -> list[dict]:
        try:
            resp = self.session.get(f"{self.base_url}/ingredients/", timeout=self.timeout)
            resp.raise_for_status()
            return resp.json().get("ingredients", [])        
        except requests.RequestException as exc:
            raise APIClientError(f"Failed to get ingredients: {exc}") from exc
        
        
    def close(self) -> None:
        self.session.close()
        
    def list_recipes_ingredient(self, ingredient_names: list[str] | None = None) -> dict:
        url = f"{self.base_url}/recipes/ingredient/"
        body_data:dict = {}
        if ingredient_names:
            body_data["ingredient_names"] = ingredient_names

        try:
            #en esta ocasion hicimos self.session ? requests.Session(). instaciamos la session de requests para que sea de la clase
            resp = self.session.post(url, json=body_data, timeout=self.timeout)
            resp.raise_for_status()
            #lo traigo como un json pero lo paso a dict con el metodo .json()
            return resp.json()
        
        except requests.RequestException as exc:
            raise APIClientError(f"Error at getting recipes: {exc}") from exc
        
        
    def import_recipes_from_excel(self, filename: str, content: bytes) -> dict:
        url = f"{self.base_url}/recipes/import-excel/"
        files = {
            "file": (
                filename,
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        }
        try:
            resp = self.session.post(url, files=files, timeout=30)
            self._check_auth(resp)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            raise APIClientError(f"Error al importar Excel en la API: {exc}") from exc
        
    def search_recipes(self, q: str) -> dict:
        url = f"{self.base_url}/recipes/search/"
        try:
            resp = self.session.get(url, params={"q": q}, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            raise APIClientError(f"Error searching recipes: {exc}") from exc