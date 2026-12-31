######################################################################
#
#   Flask Resource Generation
#
#   1. Defines admin login process & Creates admin API resource
#   2. Provides function to create multiple API resources from InputHandler class methods
#   3. Provides function to bind API resources to a flask API
#   4. Define Web UI resources
#
######################################################################
from flask import current_app, request, session, make_response
from flask.sessions import SecureCookieSessionInterface
from flask_limiter import Limiter
from flask_restful import Resource, reqparse
from inspect import getfullargspec
from hashlib import sha256
from hmac import compare_digest
from functools import partial
from markupsafe import escape
from client_address import client_address

def visitor_address():
    '''Behind nginx every request comes from loopback, so limits need the forwarded address'''
    return client_address(
        request.remote_addr or '127.0.0.1',
        request.headers.getlist('X-Forwarded-For'),
        current_app.config['TRUSTED_PROXIES']
    )

limiter = Limiter(key_func=visitor_address)

CONTENT_SECURITY_POLICY = '; '.join([
    "default-src 'self'",
    "connect-src 'self' ws: wss:",
    "style-src 'self' 'unsafe-inline'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'"
])

class SessionInterface(SecureCookieSessionInterface):
    '''Marks the cookie Secure whenever the visitor came in over HTTPS'''
    def get_cookie_secure(self, app):
        return request.is_secure or request.headers.get('X-Forwarded-Proto') == 'https'

def secure_app(app):
    app.session_interface = SessionInterface()
    app.config['SESSION_COOKIE_SAMESITE'] = 'Strict'

    @app.after_request
    def add_security_headers(response):
        response.headers['Content-Security-Policy'] = CONTENT_SECURITY_POLICY
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        return response

def is_cross_site():
    '''Browsers set this header themselves. Scripts and bots don't send it'''
    return request.headers.get('Sec-Fetch-Site') in ('cross-site', 'same-site')


######################################################################
#
#   1. Defines admin login process & Creates admin API resource
#
######################################################################
def admin_check(func=None, *args, **kwargs):
    '''wraps (via partial) @admin functions in io_functions'''
    if is_cross_site():
        return {'msg':'admin requests from other sites are not allowed', 'err':True, 'data':None}
    if 'admin' in session:
        return func(*args, **kwargs)
    else:
        return {'msg':'requires admin privileges', 'err':True, 'data':None}

class Admin(Resource):
    '''Handles admin authentication via POST and `password_hash` parameter.
    Checks if session is admin with GET'''
    decorators = [limiter.limit('10 per minute', methods=['POST'])]
    def __init__(self, password):
        super(Admin, self).__init__()
        self.hashed_pw = sha256(password.encode('utf-8')).hexdigest()

    def post(self):
        '''Handles admin login'''
        parser = reqparse.RequestParser()
        parser.add_argument(
            'password_hash',
            dest='password_hash',
            location='form',
            required=True,
            help='The admin passwords SHA256 hash'
        )
        args = parser.parse_args()
        if compare_digest(args.password_hash.encode('utf-8'), self.hashed_pw.encode('utf-8')):
            session['admin'] = True
            return {'msg':'ok!'}
        else:
            return {'err':'incorrect password'}

    def get(self):
        '''Check if session has admin credentials'''
        if 'admin' in session:
            return {'msg':'ok! you are admin', 'data':True}
        else:
            return {'msg':'you are not admin', 'data':False}


######################################################################
#
#   2. Provides function to create multiple API resources from InputHandler class methods
#
######################################################################
def rest_resource_generate(func_name, func, class_instance):
    '''Generate REST resources for an io function
    input: music_lsp
    output: 'MusicLsp', ['/music/lsp', '/music/lsp/']
    '''
    class_name = ''
    for segment in func_name.split('_'):
        class_name += segment[0].upper() + segment[1::]

    rest_url_resources = []
    rest_res = '/api/' + func_name.replace('_','/')
    rest_url_resources.append(rest_res)

    arg_list = getfullargspec(getattr(class_instance.__class__, func_name))[0]
    arg_list.remove('self')

    if arg_list:
        def post_handler():
            parser = reqparse.RequestParser()
            for arg in arg_list:
                parser.add_argument(
                    arg,
                    dest=arg,
                    location='form',
                    required=True,
                    help=arg
                )
            args = parser.parse_args()
            
            return func(**args)

        if hasattr(func, 'is_admin_method'):
            post_func = partial(admin_check, func=post_handler)
        else:
            post_func = post_handler
        rest_resource_class = type(
            class_name,
            (Resource,),
            dict(post=post_func)
        )
    else:
        if hasattr(func, 'is_admin_method'):
            post_func = partial(admin_check, func=func)
        else:
            post_func = func
        rest_resource_class = type(
            class_name,
            (Resource,),
            dict(get=post_func)
        )

    return rest_resource_class, rest_url_resources


######################################################################
#
#   3. Provides function to bind API resources to a flask API
#
######################################################################
def bind_flask_resources(flask_api, class_instance):
    '''Generate Flask RESTful API via methods of InputHandler'''
    for attr_name in dir(class_instance):
        attr = getattr(class_instance, attr_name)
        if hasattr(attr, 'is_api_method'): 
            tmp_class, rest_url_resources = rest_resource_generate(attr_name, attr, class_instance)
           
            flask_api.add_resource(tmp_class, *rest_url_resources)


######################################################################
#
#   4. Define Web UI resources
#
######################################################################
def web_ui_adder(api):
    api.add_resource(WebUI_index, '/')
    api.add_resource(WebUI_gif, '/MorphOvum.gif')
    api.add_resource(WebUI_og_image, '/morphovum-og.png')
    api.add_resource(WebUI_style_css, '/style.css')
    api.add_resource(WebUI_cp_index, '/control_panel/')
    api.add_resource(WebUI_cp_js, '/control_panel/control_panel.js')
    api.add_resource(WebUI_json, '/control_panel/api_data.json')
    api.add_resource(WebUI_favicon, '/favicon.ico')
    api.add_resource(WebUI_icon, '/icon.png')
    # JavaScript modules
    api.add_resource(WebUI_js_main, '/js/main.js')
    api.add_resource(WebUI_js_utils, '/js/utils.js')
    api.add_resource(WebUI_js_websocket, '/js/websocket.js')
    api.add_resource(WebUI_js_visualizer, '/js/visualizer.js')
    api.add_resource(WebUI_js_audio_player, '/js/audio-player.js')
    api.add_resource(WebUI_js_track_manager, '/js/track-manager.js')
    api.add_resource(WebUI_js_admin_controls, '/js/admin-controls.js')

class WebUI_index(Resource):
    def get(self):
        with open('./www/index.html') as f:
            html_content = f.read()
        
        # Inject absolute URLs for Open Graph metadata (for social media crawlers)
        base_url = request.url_root.rstrip('/')
        html_content = html_content.replace('{{BASE_URL}}', str(escape(base_url)))
        
        response = make_response(html_content)
        response.headers['Content-Type'] = 'text/html'
        return response

class WebUI_gif(Resource):
    def get(self):
        with open('./www/MorphOvum.gif', 'rb') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'image/gif'
        return response

class WebUI_og_image(Resource):
    def get(self):
        with open('./www/morphovum-og.png', 'rb') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'image/png'
        # Add cache control headers for better social media compatibility
        response.headers['Cache-Control'] = 'public, max-age=31536000'
        return response

class WebUI_style_css(Resource):
    def get(self):
        with open('./www/style.css') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'text/css'
        return response

class WebUI_cp_index(Resource):
    def get(self):
        with open('./www/control_panel.html') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'text/html'
        return response

class WebUI_cp_js(Resource):
    def get(self):
        with open('./www/control_panel.js') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/javascript'
        return response


class WebUI_json(Resource):
    def get(self):
        with open('./www/api_data.json') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/json'
        return response

class WebUI_favicon(Resource):
    def get(self):
        with open('./www/favicon.ico', 'rb') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'image/x-icon'
        return response

class WebUI_icon(Resource):
    def get(self):
        with open('./www/icon.png', 'rb') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'image/png'
        return response

class WebUI_js_main(Resource):
    def get(self):
        with open('./www/js/main.js') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/javascript'
        return response

class WebUI_js_utils(Resource):
    def get(self):
        with open('./www/js/utils.js') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/javascript'
        return response

class WebUI_js_websocket(Resource):
    def get(self):
        with open('./www/js/websocket.js') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/javascript'
        return response

class WebUI_js_visualizer(Resource):
    def get(self):
        with open('./www/js/visualizer.js') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/javascript'
        return response

class WebUI_js_audio_player(Resource):
    def get(self):
        with open('./www/js/audio-player.js') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/javascript'
        return response

class WebUI_js_track_manager(Resource):
    def get(self):
        with open('./www/js/track-manager.js') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/javascript'
        return response

class WebUI_js_admin_controls(Resource):
    def get(self):
        with open('./www/js/admin-controls.js') as f:
            response = make_response(f.read())
        response.headers['Content-Type'] = 'application/javascript'
        return response
