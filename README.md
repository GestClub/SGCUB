# SGCUB · Sistema de Gestión del Club Universitario de Berisso

![Django](https://img.shields.io/badge/Backend-Django%205-092E20?style=flat&logo=django&logoColor=white)
![React](https://img.shields.io/badge/Frontend-React%2019-61DAFB?style=flat&logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1?style=flat&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Desarrollo-Docker%20Compose-2496ED?style=flat&logo=docker&logoColor=white)

Sistema web con el que el Club Universitario de Berisso administra su padrón, sus cobranzas, la documentación de sus docentes y la comunicación con socios y familias.

Nació en 2026 como Proyecto Final de Ingeniería en Sistemas de Información de la UTN FRLP. Terminada la materia, dos de sus autores continúan el desarrollo y el mantenimiento desde la organización [GestClub](https://github.com/GestClub). Ver [Origen y equipo](#-origen-y-equipo).

---

## 📋 Descripción del Proyecto

El club dependía de un software de escritorio antiguo, cerrado, sin soporte ni documentación, que obligaba al personal administrativo a duplicar tareas en papel y ponía en riesgo los datos históricos.

SGCUB lo reemplaza por un sistema hecho a medida de la operatoria del club, que centraliza toda la información en una sola base de datos.

---

## 🧩 Funcionalidades

* **Padrón:** socios, jugadores, docentes, categorías, ligas y vínculos familiares. Planillas de jugadores en PDF.
* **Finanzas:** generación mensual de cuotas, pagos, caja, becas, devoluciones, estado de cuenta, pausas de cuotas y reportes de morosidad.
* **Documentación:** seguimiento de la documentación obligatoria de los docentes.
* **Comunicaciones:** envíos segmentados y avisos automáticos por email y WhatsApp.
* **WhatsApp:** recepción de comprobantes de pago, que el personal revisa antes de registrarlos.
* **Automatizaciones:** tareas programadas, como la generación de cuotas y la recategorización.
* **Administración:** usuarios, configuración, auditoría y backup con restauración.

El sistema lo usa el personal del club, con un único tipo de usuario. Los socios y las familias no ingresan: solo reciben las comunicaciones.

---

## 🛠️ Stack Tecnológico

* **Backend:** Python, Django 5 y Django REST Framework; Django Q2 para las tareas en segundo plano
* **Frontend:** React 19, Vite, Mantine 6 y Tailwind CSS 4
* **Base de datos:** PostgreSQL 15
* **Desarrollo:** Docker Compose
* **CI/CD:** GitHub Actions

---

## 🚀 Arquitectura y Despliegue

Docker se usa solo para desarrollo. En producción:

* **Frontend:** alojado en Vercel, se despliega al mergear a `main`.
* **Backend, base de datos y archivos:** corren en la PC del club como servicios de Windows, sin Docker, y se publican con Tailscale Funnel. Los datos quedan en el equipo del club.
* **Actualización:** una tarea nocturna de la PC del club trae los cambios de `main`, con un backup previo.

La instalación, los backups y la configuración de WhatsApp están en la [guía de despliegue](deploy/windows/README.md).

---
## ⚙️ Configuración Inicial de Variables de Entorno

Antes de ejecutar el proyecto, crea un archivo `.env` en la raíz del repositorio. Estas son las variables básicas; las de email, archivos, backup y WhatsApp están en [.env-example](.env-example):

```env
DB_NAME=sgcub_db
DB_USER=sgcub_user
DB_PASSWORD=tu_contraseña_segura_aqui
DB_HOST=db
DB_PORT=5432
DEBUG=True
SECRET_KEY=cambiar_por_una_clave_larga_y_aleatoria
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
ADMIN_DNI=12345678
ADMIN_PASSWORD=admin
```
> ⚠️ **Importante:** La variable `DB_PASSWORD` es obligatoria para Docker Compose.

> 🔑 **Administrador inicial:** al levantar el backend se crea automáticamente el primer usuario usando `ADMIN_DNI` y `ADMIN_PASSWORD`, solo si todavía no existe. Se ingresa con ese DNI y esa contraseña, y en el primer ingreso el sistema pide cambiarla. Desde la sección **Usuarios** se crean el resto de los usuarios.

---
## 🐳 Desarrollo con Docker Compose (Recomendado)

Requisito: Tener instalado y en ejecución Docker Desktop.

### 1. Construir y levantar los servicios
Levanta la base de datos PostgreSQL, el backend en Django, las tareas en segundo plano y el frontend en React:

```bash
docker compose up --build
```

*(Para ejecutarlo en segundo plano, añade el flag `-d`: `docker compose up --build -d`)*

### 2. Migraciones y administrador inicial (automático)
Al arrancar, el backend aplica las migraciones pendientes y crea el administrador inicial definido en el `.env`. No hace falta correr `migrate` a mano.

Si `ADMIN_DNI` / `ADMIN_PASSWORD` no están definidos, o se perdió el acceso, se puede crear un superusuario a mano (el **Username** debe ser un DNI sin puntos, porque es lo que pide el login):
```bash
docker compose exec backend python manage.py createsuperuser
```

### 3. Acceso a los servicios
* **Frontend (React):** http://localhost:5173 — se ingresa con DNI y contraseña
* **Backend API / Admin (Django):** http://localhost:8000
* **PostgreSQL (Host):** `127.0.0.1:5433`

### 4. Detener el entorno
```bash
# Detener contenedores conservando la base de datos
docker compose down

# Detener eliminando volúmenes (reinicio limpio de la BD)
docker compose down -v
```

---

## ▶️ Desarrollo sin Docker

Si no se define `DB_HOST`, el backend usa SQLite.

### Backend (Django)
1. Ir a la carpeta del backend:
   ```bash
   cd Backend
   ```
2. Activar el entorno virtual:
   - Windows PowerShell:
     ```powershell
     .\env\Scripts\Activate.ps1
     ```
   - Windows CMD:
     ```cmd
     .\env\Scripts\activate.bat
     ```
3. Instalar dependencias (si hace falta):
   ```bash
   pip install -r requirements.txt
   ```
4. Aplicar migraciones y crear el administrador inicial (lee `ADMIN_DNI` y `ADMIN_PASSWORD` de las variables de entorno):
   ```bash
   python manage.py migrate
   python manage.py create_initial_admin
   ```
5. Levantar el servidor local:
   ```bash
   python manage.py runserver
   ```
6. Ejecutar las tareas en segundo plano (en otra terminal):
   ```bash
   python manage.py qcluster
   ```

### Frontend (React / Vite)
1. Ir a la carpeta del frontend:
   ```bash
   cd Frontend/SGCUB
   ```
2. Instalar dependencias:
   ```bash
   npm install
   ```
3. Levantar el servidor de desarrollo:
   ```bash
   npm run dev
   ```

> El backend se ejecuta por defecto en `http://127.0.0.1:8000` y el frontend en el puerto que Vite asigne, normalmente `http://127.0.0.1:5173`.

---

## 🔀 Flujo de Trabajo

1. Crear una rama a partir de `dev`.
2. Abrir un pull request hacia `dev`. El CI corre las pruebas del backend y la compilación y el linting del frontend.
3. Para publicar, abrir un pull request de `dev` a `main`. Es la única rama de origen que se acepta.

---

## 👥 Origen y Equipo

### Desarrollo y mantenimiento actual
* Damián Alvite
* Benjamín Elizalde

### Proyecto original
SGCUB fue desarrollado por el Grupo N°12 de la asignatura Proyecto Final (2026), de Ingeniería en Sistemas de Información de la UTN FRLP, integrado por:

* Damián Alvite
* Rodrigo Capre
* Emiliano Di Grappa
* Benjamín Elizalde
* Máximo Preneste

---

## 📄 Licencia

Todos los derechos reservados a sus autores.
