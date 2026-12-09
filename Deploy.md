# Desplegar en el VPS (OVHcloud VPS-1)

Resultado: `https://contenido.knossosconsulting.com` abierto para el equipo y el worker funcionando 24/7.

## Qué va dónde

| Qué | Dónde vive | ¿En GitHub? |
|---|---|---|
| Código (`app.py`, `agent/`, `templates/`, `static/`, `assets/`, `config.yaml`, Docker…) | GitHub → servidor | Sí (repo **privado**) |
| Claves (`.env`) | Solo en el servidor (y tu portátil) | **No** |
| Datos (`weeks/`, `editorial/`, `context/`, `library/`, `backups/`) | Solo en el servidor | **No** |

No hay base de datos: todo son archivos JSON/Markdown en esas carpetas.

## 1. Servidor
- OVHcloud **VPS-1**, centro de datos en Europa, imagen **Ubuntu 24.04**.
- Entra por SSH (`ssh ubuntu@IP`) e instala Docker y git:
  ```bash
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker $USER   # sal y vuelve a entrar
  sudo apt install -y git
  ```

## 2. Dominio
En el DNS de knossosconsulting.com crea un registro **A**: `contenido` → IP del VPS.

## 3. Código
En tu portátil (una vez):
```bash
git init && git add . && git commit -m "Primera versión"
git remote add origin git@github.com:knossos/knossos-social-agent.git
git push -u origin main
```
Comprueba antes con `git status` que **no** aparece `.env` ni las carpetas de datos.

En el servidor (usa una *deploy key* o un token de solo lectura de GitHub):
```bash
git clone git@github.com:knossos/knossos-social-agent.git
cd knossos-social-agent
```

## 4. Claves y datos (desde tu portátil)
```bash
scp -r .env weeks editorial context library ubuntu@IP:~/knossos-social-agent/
```
Luego, en el servidor, edita el `.env` (`nano .env`):
- `APP_PASSWORD=` una contraseña para el equipo
- `APP_URL=https://contenido.knossosconsulting.com`
- `APP_DOMAIN=contenido.knossosconsulting.com`
- `ZOHO_DRY_RUN=1` mientras pruebas; bórralo cuando quieras programar de verdad.

Protege el archivo: `chmod 600 .env`

## 5. Arrancar
```bash
docker compose up -d --build
```
En 1-2 minutos la web funciona con HTTPS. Ver el worker: `docker compose logs -f worker`.

## 6. Importante
- **Apaga el worker de tu portátil** (o deja en tu `.env` local `ZOHO_DRY_RUN=1` y no lo arranques). Dos workers = trabajo doble.
- Activa el backup automático de OVH y, de vez en cuando, descarga `backups/`.

## Actualizar a una versión nueva
En tu portátil: `git commit -am "..." && git push`. En el servidor:
```bash
./actualizar.sh
```
Hace copia de los datos, `git pull`, reconstruye y te enseña el estado. Los datos y el `.env` no se tocan.