# Prueba de carga (#24)

Herramientas: `pip install locust waitress mysqlclient` (además de `requirements.txt`).
Resultados y conclusiones: `docs/PRUEBA_CARGA.md` en el repo de la app.

```bash
# 1. Usuarios de prueba (carga-N@loadtest.local) en la BD local
PYTHONPATH=scripts/carga DJANGO_SETTINGS_MODULE=loadtest_settings \
  python manage.py shell -c "exec(open('scripts/carga/usuarios.py').read()); crear(30)"
# 2. Servidor de prueba en el puerto 8001 (deja libre el 8000)
python scripts/carga/servidor.py
# 3. Carga: 25, 50 y 100 usuarios durante 2 minutos
locust -f scripts/carga/locustfile.py --headless -u 50 -r 5 -t 120s -H http://127.0.0.1:8001 --only-summary
# 4. Borrar los usuarios y sus valoraciones (recalcula las valoraciones medias)
PYTHONPATH=scripts/carga DJANGO_SETTINGS_MODULE=loadtest_settings \
  python manage.py shell -c "exec(open('scripts/carga/usuarios.py').read()); borrar()"
```

Los "POST me gusta" con 400 son esperados: el servidor rechaza un segundo "me gusta" del mismo usuario.
