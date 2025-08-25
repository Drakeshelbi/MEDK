\# Sistema de Administración Empresarial



Sistema completo de administración empresarial desarrollado con Flask, Python y PyODBC para SQL Server. Incluye módulos para gestión de empleados, recursos humanos, eventos, sistemas, contaduría, marketing, compras, tesorería, almacén, maquinaria y más.



\## 🚀 Características Principales



\- \*\*Gestión de Empleados\*\*: CRUD completo, perfiles, documentos

\- \*\*Recursos Humanos\*\*: Expedientes, documentos, control de personal

\- \*\*Eventos\*\*: Planificación y seguimiento de eventos empresariales

\- \*\*Sistemas\*\*: Inventario TI, tickets de soporte, documentación

\- \*\*Módulos Departamentales\*\*: Cada departamento tiene su propio panel

\- \*\*Control de Acceso\*\*: Permisos por departamento y roles

\- \*\*Interfaz Responsiva\*\*: CSS puro, sin dependencias externas

\- \*\*Reportes\*\*: Exportación a CSV, impresión de reportes



\## 📋 Prerequisitos



\- Python 3.8 o superior

\- SQL Server 2017 o superior

\- ODBC Driver 17 for SQL Server

\- Windows/Linux/MacOS



\## 🔧 Instalación



\### 1. Clonar o descargar el proyecto



```bash

\# Si tienes git instalado

git clone <url\_del\_repositorio>

cd sistema-empresarial



\# O descargar y extraer el ZIP

```



\### 2. Crear entorno virtual



```bash

\# Windows

python -m venv venv

venv\\Scripts\\activate



\# Linux/Mac

python3 -m venv venv

source venv/bin/activate

```



\### 3. Instalar dependencias



```bash

pip install -r requirements.txt

```



\### 4. Configurar SQL Server



\#### Crear la base de datos:

1\. Abre SQL Server Management Studio

2\. Conecta a tu instancia de SQL Server

3\. Ejecuta el script SQL proporcionado para crear la base de datos `EmpresaDB`



\#### Configurar ODBC Driver:

\- \*\*Windows\*\*: Generalmente ya está instalado

\- \*\*Linux\*\*: 

&nbsp; ```bash

&nbsp; curl https://packages.microsoft.com/keys/microsoft.asc | apt-key add -

&nbsp; curl https://packages.microsoft.com/config/ubuntu/20.04/prod.list > /etc/apt/sources.list.d/mssql-release.list

&nbsp; apt-get update

&nbsp; ACCEPT\_EULA=Y apt-get install -y msodbcsql17

&nbsp; ```



\### 5. Configurar la aplicación



Edita el archivo `config.py` con tus datos:



```python

DATABASE\_CONFIG = {

&nbsp;   'server': 'tu\_servidor',        # localhost o IP del servidor

&nbsp;   'database': 'EmpresaDB',        # Nombre de la base de datos

&nbsp;   'username': 'tu\_usuario',       # Usuario de SQL Server

&nbsp;   'password': 'tu\_contraseña',    # Contraseña

&nbsp;   'driver': '{ODBC Driver 17 for SQL Server}'

}

```



\### 6. Inicializar datos de ejemplo



```bash

python config.py

```



Esto creará:

\- Departamentos básicos

\- Empleados de ejemplo  

\- Usuarios de prueba

\- Datos iniciales



\### 7. Ejecutar la aplicación



```bash

python app.py

```



La aplicación estará disponible en: `http://localhost:5000`



\## 👤 Usuarios de Prueba



Después de inicializar la base de datos, podrás usar estos usuarios:



| Usuario | Contraseña | Departamento | Permisos |

|---------|------------|--------------|----------|

| admin | admin123 | Gerencia | Administrador completo |

| rh.manager | rh123 | Recursos Humanos | Gestión de empleados |

| sistemas | sys123 | Sistemas | Inventario TI, tickets |

| contador | cont123 | Contaduría | Finanzas y contabilidad |

| marketing | mkt123 | Marketing | Campañas y eventos |



\## 📁 Estructura del Proyecto



```

sistema-empresarial/

│

├── app.py              # Aplicación principal

├── config.py           # Configuración y datos iniciales

├── requirements.txt    # Dependencias Python

├── README.md          # Esta guía

│

├── templates/         # Plantillas HTML

│   ├── base.html      # Plantilla base

│   ├── login.html     # Página de login

│   ├── dashboard.html # Panel principal

│   ├── empleados/     # Plantillas de empleados

│   ├── rh/           # Plantillas de RH

│   ├── eventos/      # Plantillas de eventos

│   ├── sistemas/     # Plantillas de sistemas

│   └── errors/       # Páginas de error

│

├── uploads/          # Archivos subidos

│   ├── empleados/    # Documentos de empleados

│   ├── eventos/      # Archivos de eventos

│   ├── sistemas/     # Documentación técnica

│   └── ...

│

├── logs/            # Archivos de log

└── backups/         # Respaldos automáticos

```



\## 🎯 Módulos Disponibles



\### 👥 \*\*Empleados\*\*

\- Lista completa de empleados

\- Perfiles detallados

\- Filtros y búsqueda

\- Exportar reportes

\- Control de estado (activo/inactivo)



\### 📋 \*\*Recursos Humanos\*\*

\- Gestión de expedientes

\- Subida de documentos

\- Control de vacaciones

\- Evaluaciones de desempeño

\- Historial laboral



\### 📅 \*\*Eventos\*\*

\- Planificación de eventos

\- Asignación de responsables

\- Control de presupuestos

\- Seguimiento de estados

\- Reportes de actividades



\### 💻 \*\*Sistemas\*\*

\- Inventario de equipos TI

\- Sistema de tickets

\- Asignación de equipos

\- Mantenimiento preventivo

\- Documentación técnica

