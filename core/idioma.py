"""
Idioma de las páginas web del backend (legales y restablecer contraseña) y del correo de recuperación.

La API sigue respondiendo igual; esto solo afecta al HTML y al correo. Orden: `?lang=` (los enlaces de
la app y del correo lo llevan), idioma guardado en la sesión (solo restablecer contraseña: Django
redirige y pierde el `?lang=`), cabecera `Accept-Language` (la app la envía en cada petición) y español.
El español es el idioma de referencia: los textos legales en inglés y francés son traducciones.
"""
from django.utils import translation
from django.utils.translation.trans_real import parse_accept_lang_header

IDIOMAS = ('es', 'en', 'fr')
POR_DEFECTO = 'es'
CLAVE_SESION = 'idioma_paginas'


def _valido(codigo):
    codigo = (codigo or '').strip().lower().replace('_', '-').split('-')[0]
    return codigo if codigo in IDIOMAS else None


def idioma_de(request, usar_sesion=False):
    if idioma := _valido(request.GET.get('lang')):
        return idioma
    if usar_sesion and hasattr(request, 'session') and (idioma := _valido(request.session.get(CLAVE_SESION))):
        return idioma
    for codigo, _calidad in parse_accept_lang_header(request.META.get('HTTP_ACCEPT_LANGUAGE', '')):
        if idioma := _valido(codigo):
            return idioma
    return POR_DEFECTO


def sufijo_lang(idioma):
    """Para los enlaces entre páginas: el español no lleva parámetro."""
    return '' if idioma == POR_DEFECTO else f'?lang={idioma}'


class ConIdioma:
    """
    Mixin de vista: elige el idioma, traduce también los mensajes de Django (p. ej. los validadores de
    contraseña) y pasa `idioma`, `lang` (sufijo para enlaces) y `t` (textos de la interfaz).
    Con `recordar_idioma` lo guarda en la sesión; las páginas legales no, para no crear la cookie.
    """
    recordar_idioma = False

    def dispatch(self, request, *args, **kwargs):
        self.idioma = idioma_de(request, usar_sesion=self.recordar_idioma)
        if self.recordar_idioma and request.GET.get('lang'):
            request.session[CLAVE_SESION] = self.idioma
        with translation.override(self.idioma):
            response = super().dispatch(request, *args, **kwargs)
            if hasattr(response, 'render'):
                response.render()
        response.headers['Content-Language'] = self.idioma
        patch_vary = response.headers.get('Vary')
        response.headers['Vary'] = f'{patch_vary}, Accept-Language' if patch_vary else 'Accept-Language'
        return response

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(idioma=self.idioma, lang=sufijo_lang(self.idioma), t=TEXTOS[self.idioma])
        return ctx


TEXTOS = {
    'es': {
        'nav_privacidad': 'Privacidad', 'nav_terminos': 'Términos', 'nav_cookies': 'Cookies',
        'nav_eliminar': 'Eliminar cuenta', 'idioma': 'Idioma',
        'traduccion': '',
        'restablecer_titulo': 'Nueva contraseña', 'restablecer_h1': 'Crea una contraseña nueva',
        'restablecer_nueva': 'Contraseña nueva', 'restablecer_repite': 'Repite la contraseña',
        'restablecer_ayuda': 'Al menos 8 caracteres; no puede ser solo números ni una contraseña muy común.',
        'restablecer_guardar': 'Guardar contraseña',
        'restablecer_invalido': 'Este enlace ya no es válido: caduca en 1 hora y solo se puede usar una vez.',
        'restablecer_pide_otro': 'Pide uno nuevo desde la app, en «¿Olvidaste tu contraseña?».',
        'listo_titulo': 'Contraseña actualizada',
        'listo_texto': 'Ya puedes volver a la app e iniciar sesión con tu contraseña nueva.',
        'listo_sesiones': 'Por seguridad, la sesión se cerrará en los demás dispositivos donde estuviera '
                          'abierta (como mucho en 1 hora).',
    },
    'en': {
        'nav_privacidad': 'Privacy', 'nav_terminos': 'Terms', 'nav_cookies': 'Cookies',
        'nav_eliminar': 'Delete account', 'idioma': 'Language',
        'traduccion': 'This is a translation provided for convenience. In case of any discrepancy, the '
                      'Spanish version prevails.',
        'restablecer_titulo': 'New password', 'restablecer_h1': 'Create a new password',
        'restablecer_nueva': 'New password', 'restablecer_repite': 'Repeat the password',
        'restablecer_ayuda': 'At least 8 characters; it cannot be only numbers or a very common password.',
        'restablecer_guardar': 'Save password',
        'restablecer_invalido': 'This link is no longer valid: it expires after 1 hour and can only be used once.',
        'restablecer_pide_otro': 'Request a new one from the app, under “Forgot your password?”.',
        'listo_titulo': 'Password updated',
        'listo_texto': 'You can now go back to the app and log in with your new password.',
        'listo_sesiones': 'For security, you will be logged out on any other devices where you were logged '
                          'in (within 1 hour at most).',
    },
    'fr': {
        'nav_privacidad': 'Confidentialité', 'nav_terminos': 'Conditions', 'nav_cookies': 'Cookies',
        'nav_eliminar': 'Supprimer le compte', 'idioma': 'Langue',
        'traduccion': 'Ceci est une traduction fournie à titre informatif. En cas de divergence, la '
                      'version espagnole prévaut.',
        'restablecer_titulo': 'Nouveau mot de passe', 'restablecer_h1': 'Créez un nouveau mot de passe',
        'restablecer_nueva': 'Nouveau mot de passe', 'restablecer_repite': 'Répétez le mot de passe',
        'restablecer_ayuda': 'Au moins 8 caractères ; il ne peut pas contenir uniquement des chiffres ni être '
                             'un mot de passe trop courant.',
        'restablecer_guardar': 'Enregistrer le mot de passe',
        'restablecer_invalido': 'Ce lien n’est plus valide : il expire au bout d’1 heure et ne peut être utilisé '
                                'qu’une seule fois.',
        'restablecer_pide_otro': 'Demandez-en un nouveau depuis l’application, dans « Mot de passe oublié ? ».',
        'listo_titulo': 'Mot de passe mis à jour',
        'listo_texto': 'Vous pouvez revenir à l’application et vous connecter avec votre nouveau mot de passe.',
        'listo_sesiones': 'Par sécurité, la session sera fermée sur les autres appareils où elle était ouverte '
                          '(dans un délai d’1 heure maximum).',
    },
}
