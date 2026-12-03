"""
Catálogo de películas - CRUD en terminal con rich
Patrón: Modelo - Vista - Controlador (MVC)

Requisitos:  pip install rich
Ejecución:   python catalogo_peliculas.py
"""

import re
import sqlite3
from datetime import date

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text


# ======================================================================
# EXCEPCIONES PERSONALIZADAS
# ======================================================================
class ValidacionError(Exception):
    """Datos de entrada inválidos."""


class PeliculaNoEncontradaError(Exception):
    """No existe una película con el ID indicado."""


class ErrorBaseDatos(Exception):
    """Error al operar con la base de datos."""


# ======================================================================
# MODELO: datos, validación y acceso a SQLite
# ======================================================================
class PeliculaModelo:
    ANIO_MIN = 1888  # primera película de la historia
    CAMPOS = ("titulo", "director", "anio", "genero", "duracion", "calificacion")

    def __init__(self, ruta_db: str = "peliculas.db"):
        self.ruta_db = ruta_db
        self._crear_tabla()

    # ---------- acceso a la base de datos ----------
    def _ejecutar(self, sql: str, params: tuple = (), fetch: str | None = None):
        """Ejecuta una sentencia SQL con manejo completo de errores.

        fetch: "all" -> lista de dicts | "one" -> dict o None
               "id"  -> lastrowid      | None  -> filas afectadas
        """
        conexion = None
        try:
            conexion = sqlite3.connect(self.ruta_db)
            conexion.row_factory = sqlite3.Row
            cursor = conexion.execute(sql, params)

            if fetch == "all":
                resultado = [dict(fila) for fila in cursor.fetchall()]
            elif fetch == "one":
                fila = cursor.fetchone()
                resultado = dict(fila) if fila else None
            elif fetch == "id":
                resultado = cursor.lastrowid
            else:
                resultado = cursor.rowcount
        except sqlite3.IntegrityError as e:
            if conexion:
                conexion.rollback()
            raise ErrorBaseDatos(
                "Ya existe una película con ese título y año."
            ) from e
        except sqlite3.OperationalError as e:
            if conexion:
                conexion.rollback()
            raise ErrorBaseDatos(f"Error operacional de la base de datos: {e}") from e
        except sqlite3.Error as e:
            if conexion:
                conexion.rollback()
            raise ErrorBaseDatos(f"Error de base de datos: {e}") from e
        else:
            conexion.commit()  # solo si todo salió bien
            return resultado
        finally:
            if conexion:
                conexion.close()  # siempre se cierra la conexión

    def _crear_tabla(self) -> None:
        self._ejecutar(
            """
            CREATE TABLE IF NOT EXISTS peliculas (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo       TEXT    NOT NULL,
                director     TEXT    NOT NULL,
                anio         INTEGER NOT NULL,
                genero       TEXT    NOT NULL,
                duracion     INTEGER NOT NULL,
                calificacion REAL    NOT NULL,
                UNIQUE (titulo, anio)
            )
            """
        )

    # ---------- validación ----------
    @staticmethod
    def _parsear_duracion(texto) -> int:
        """Acepta '121', '2 horas', '2h 30m', '90 min', etc. y devuelve minutos."""
        t = str(texto).strip().lower()
        if t.isdigit():
            return int(t)
        m = re.fullmatch(
            r"(?:(\d+)\s*(?:h|hr|hrs|hora|horas))?\s*"
            r"(?:(\d+)\s*(?:m|min|mins|minuto|minutos))?",
            t,
        )
        if m and (m.group(1) or m.group(2)):
            return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)
        raise ValueError(f"duración no reconocida: {texto!r}")

    def validar_campo(self, campo: str, valor):
        """Valida y convierte UN campo. Lanza ValidacionError indicando cuál falló."""
        ejemplos = {
            "anio": "1977",
            "duracion": "121 o 2h 1m",
            "calificacion": "8.5",
        }
        try:
            if campo in ("titulo", "director", "genero"):
                texto = str(valor).strip()
                if not texto:
                    raise ValidacionError(f"'{campo}' no puede estar vacío.")
                return texto
            if campo == "anio":
                convertido = int(str(valor).strip())
            elif campo == "duracion":
                convertido = self._parsear_duracion(valor)
            elif campo == "calificacion":
                convertido = float(str(valor).strip().replace(",", "."))
            else:
                raise ValidacionError(f"Campo desconocido: '{campo}'.")
        except (TypeError, ValueError) as e:
            raise ValidacionError(
                f"'{campo}' no es válido: {valor!r} (ejemplo: {ejemplos[campo]})."
            ) from e
        else:
            # Reglas de rango, solo si la conversión fue exitosa
            if campo == "anio":
                anio_max = date.today().year + 5
                if not self.ANIO_MIN <= convertido <= anio_max:
                    raise ValidacionError(
                        f"El año debe estar entre {self.ANIO_MIN} y {anio_max}."
                    )
            elif campo == "duracion" and convertido <= 0:
                raise ValidacionError("La duración debe ser mayor que 0 minutos.")
            elif campo == "calificacion" and not 0 <= convertido <= 10:
                raise ValidacionError("La calificación debe estar entre 0 y 10.")
            return convertido

    def validar(self, datos: dict) -> dict:
        """Valida todos los campos (defensa final antes de tocar la base de datos)."""
        return {campo: self.validar_campo(campo, datos.get(campo)) for campo in self.CAMPOS}

    # ---------- operaciones CRUD ----------
    def crear(self, datos: dict) -> int:
        d = self.validar(datos)
        return self._ejecutar(
            "INSERT INTO peliculas (titulo, director, anio, genero, duracion, calificacion) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (d["titulo"], d["director"], d["anio"], d["genero"], d["duracion"], d["calificacion"]),
            fetch="id",
        )

    def listar(self) -> list[dict]:
        return self._ejecutar("SELECT * FROM peliculas ORDER BY id", fetch="all")

    def obtener(self, id_pelicula: int) -> dict:
        pelicula = self._ejecutar(
            "SELECT * FROM peliculas WHERE id = ?", (id_pelicula,), fetch="one"
        )
        if pelicula is None:
            raise PeliculaNoEncontradaError(f"No existe una película con ID {id_pelicula}.")
        return pelicula

    def buscar(self, termino: str) -> list[dict]:
        patron = f"%{termino.strip()}%"
        return self._ejecutar(
            "SELECT * FROM peliculas WHERE titulo LIKE ? OR director LIKE ? OR genero LIKE ? "
            "ORDER BY id",
            (patron, patron, patron),
            fetch="all",
        )

    def actualizar(self, id_pelicula: int, datos: dict) -> None:
        d = self.validar(datos)
        filas = self._ejecutar(
            "UPDATE peliculas SET titulo=?, director=?, anio=?, genero=?, duracion=?, "
            "calificacion=? WHERE id=?",
            (d["titulo"], d["director"], d["anio"], d["genero"], d["duracion"],
             d["calificacion"], id_pelicula),
        )
        if filas == 0:
            raise PeliculaNoEncontradaError(f"No existe una película con ID {id_pelicula}.")

    def eliminar(self, id_pelicula: int) -> None:
        filas = self._ejecutar("DELETE FROM peliculas WHERE id = ?", (id_pelicula,))
        if filas == 0:
            raise PeliculaNoEncontradaError(f"No existe una película con ID {id_pelicula}.")


# ======================================================================
# VISTA: todo lo que se muestra / pregunta en la terminal (rich)
# ======================================================================
class PeliculaVista:
    def __init__(self):
        self.console = Console()

    # ---------- menú ----------
    def mostrar_menu(self) -> None:
        opciones = Table(show_header=False, box=None, padding=(0, 2))
        opciones.add_column(style="bold cyan", justify="right")
        opciones.add_column()
        for clave, texto in (
            ("1", "Listar películas"),
            ("2", "Agregar película"),
            ("3", "Ver detalle"),
            ("4", "Editar película"),
            ("5", "Eliminar película"),
            ("6", "Buscar"),
            ("0", "Salir"),
        ):
            opciones.add_row(clave, texto)
        self.console.print()
        self.console.print(
            Panel(opciones, title="🎬 Catálogo de Películas", border_style="cyan",
                  box=box.ROUNDED, expand=False)
        )

    def pedir_opcion(self) -> str:
        return Prompt.ask("[bold]Elige una opción[/bold]", choices=list("0123456"), show_choices=False)

    # ---------- entradas ----------
    def pedir_id(self, accion: str) -> str:
        return Prompt.ask(f"ID de la película a {accion}")

    def pedir_termino(self) -> str:
        return Prompt.ask("Buscar por título, director o género")

    def pedir_campo(self, etiqueta: str, actual=None) -> str:
        """Pide UN campo. Si hay valor actual, Enter lo conserva."""
        if actual is not None:
            return Prompt.ask(etiqueta, default=str(actual))
        return Prompt.ask(etiqueta)

    def confirmar(self, mensaje: str) -> bool:
        return Confirm.ask(f"[yellow]{mensaje}[/yellow]", default=False)

    # ---------- salidas ----------
    @staticmethod
    def _color_calificacion(valor: float) -> str:
        if valor >= 8:
            return "green"
        if valor >= 6:
            return "yellow"
        return "red"

    def mostrar_tabla(self, peliculas: list[dict], titulo: str = "Películas") -> None:
        if not peliculas:
            self.info("No hay películas para mostrar.")
            return
        tabla = Table(title=titulo, box=box.ROUNDED, header_style="bold magenta")
        tabla.add_column("ID", justify="right", style="cyan")
        tabla.add_column("Título", style="bold")
        tabla.add_column("Director")
        tabla.add_column("Año", justify="center")
        tabla.add_column("Género")
        tabla.add_column("Duración", justify="right")
        tabla.add_column("Calif.", justify="center")
        for p in peliculas:
            color = self._color_calificacion(p["calificacion"])
            tabla.add_row(
                str(p["id"]), p["titulo"], p["director"], str(p["anio"]), p["genero"],
                f"{p['duracion']} min", Text(f"★ {p['calificacion']:.1f}", style=color),
            )
        self.console.print(tabla)

    def mostrar_detalle(self, p: dict) -> None:
        color = self._color_calificacion(p["calificacion"])
        contenido = (
            f"[bold]Director:[/bold]     {p['director']}\n"
            f"[bold]Año:[/bold]          {p['anio']}\n"
            f"[bold]Género:[/bold]       {p['genero']}\n"
            f"[bold]Duración:[/bold]     {p['duracion']} min\n"
            f"[bold]Calificación:[/bold] [{color}]★ {p['calificacion']:.1f} / 10[/{color}]"
        )
        self.console.print(
            Panel(contenido, title=f"#{p['id']} · {p['titulo']}", border_style="magenta",
                  box=box.ROUNDED, expand=False)
        )

    def exito(self, mensaje: str) -> None:
        self.console.print(f"[bold green]✔ {mensaje}[/bold green]")

    def error(self, mensaje: str) -> None:
        self.console.print(f"[bold red]✘ {mensaje}[/bold red]")

    def advertencia(self, mensaje: str) -> None:
        self.console.print(f"[bold yellow]⚠ {mensaje}[/bold yellow]")

    def info(self, mensaje: str) -> None:
        self.console.print(f"[dim]ℹ {mensaje}[/dim]")

    def pausa(self) -> None:
        try:
            Prompt.ask("\n[dim]Presiona Enter para continuar[/dim]", default="", show_default=False)
        except (KeyboardInterrupt, EOFError):
            pass  # si se interrumpe la pausa, simplemente se vuelve al menú

    def despedida(self) -> None:
        self.console.print("\n[bold cyan]¡Hasta luego! 🎬[/bold cyan]")


# ======================================================================
# CONTROLADOR: conecta vista y modelo, y centraliza el manejo de errores
# ======================================================================
class PeliculaControlador:
    ETIQUETAS = {
        "titulo": "Título",
        "director": "Director",
        "anio": "Año",
        "genero": "Género",
        "duracion": "Duración (min, también acepta '2h 30m')",
        "calificacion": "Calificación (0-10)",
    }

    def __init__(self, modelo: PeliculaModelo, vista: PeliculaVista):
        self.modelo = modelo
        self.vista = vista
        self.acciones = {
            "1": self.listar,
            "2": self.agregar,
            "3": self.ver_detalle,
            "4": self.editar,
            "5": self.eliminar,
            "6": self.buscar,
        }

    # ---------- utilidades ----------
    @staticmethod
    def _a_id(texto: str) -> int:
        try:
            id_pelicula = int(texto)
        except (TypeError, ValueError) as e:
            raise ValidacionError("El ID debe ser un número entero.") from e
        else:
            if id_pelicula <= 0:
                raise ValidacionError("El ID debe ser un entero positivo.")
            return id_pelicula

    def _pedir_datos(self, actual: dict | None = None) -> dict:
        """Pide cada campo y lo valida al instante; si falla, repite SOLO ese campo."""
        datos = {}
        for campo in self.modelo.CAMPOS:
            valor_actual = actual.get(campo) if actual else None
            while True:
                valor = self.vista.pedir_campo(self.ETIQUETAS[campo], valor_actual)
                try:
                    datos[campo] = self.modelo.validar_campo(campo, valor)
                except ValidacionError as e:
                    self.vista.advertencia(str(e))
                else:
                    break
        return datos

    # ---------- acciones (devuelven un mensaje de éxito o None) ----------
    def listar(self) -> str | None:
        self.vista.mostrar_tabla(self.modelo.listar(), "Catálogo completo")

    def agregar(self) -> str:
        datos = self._pedir_datos()
        nuevo_id = self.modelo.crear(datos)
        return f"Película agregada con ID {nuevo_id}."

    def ver_detalle(self) -> str | None:
        id_pelicula = self._a_id(self.vista.pedir_id("consultar"))
        self.vista.mostrar_detalle(self.modelo.obtener(id_pelicula))

    def editar(self) -> str:
        id_pelicula = self._a_id(self.vista.pedir_id("editar"))
        actual = self.modelo.obtener(id_pelicula)
        self.vista.info("Presiona Enter para conservar el valor actual.")
        datos = self._pedir_datos(actual)
        self.modelo.actualizar(id_pelicula, datos)
        return f"Película {id_pelicula} actualizada."

    def eliminar(self) -> str | None:
        id_pelicula = self._a_id(self.vista.pedir_id("eliminar"))
        pelicula = self.modelo.obtener(id_pelicula)
        self.vista.mostrar_detalle(pelicula)
        if not self.vista.confirmar("¿Seguro que deseas eliminarla?"):
            self.vista.info("Eliminación cancelada.")
            return None
        self.modelo.eliminar(id_pelicula)
        return f"Película {id_pelicula} eliminada."

    def buscar(self) -> str | None:
        termino = self.vista.pedir_termino()
        if not termino.strip():
            raise ValidacionError("Escribe al menos un carácter para buscar.")
        resultados = self.modelo.buscar(termino)
        self.vista.mostrar_tabla(resultados, f"Resultados para '{termino.strip()}'")

    # ---------- ejecución de una acción con manejo de errores ----------
    def _ejecutar_accion(self, accion) -> None:
        try:
            mensaje = accion()
        except ValidacionError as e:
            self.vista.advertencia(f"Datos inválidos: {e}")
        except PeliculaNoEncontradaError as e:
            self.vista.error(str(e))
        except ErrorBaseDatos as e:
            self.vista.error(f"Base de datos: {e}")
        except (KeyboardInterrupt, EOFError):
            self.vista.advertencia("Operación cancelada por el usuario.")
        except Exception as e:  # último recurso: el programa no debe caerse
            self.vista.error(f"Error inesperado ({type(e).__name__}): {e}")
        else:
            if mensaje:
                self.vista.exito(mensaje)
        finally:
            self.vista.pausa()

    # ---------- bucle principal ----------
    def ejecutar(self) -> None:
        try:
            while True:
                self.vista.mostrar_menu()
                opcion = self.vista.pedir_opcion()
                if opcion == "0":
                    break
                self._ejecutar_accion(self.acciones[opcion])
        except (KeyboardInterrupt, EOFError):
            self.vista.advertencia("Interrupción detectada. Saliendo...")
        finally:
            self.vista.despedida()


# ======================================================================
# PUNTO DE ENTRADA
# ======================================================================
def main() -> None:
    vista = PeliculaVista()
    try:
        modelo = PeliculaModelo("peliculas.db")
    except ErrorBaseDatos as e:
        vista.error(f"No se pudo inicializar la base de datos: {e}")
        return
    except Exception as e:
        vista.error(f"Error inesperado al iniciar ({type(e).__name__}): {e}")
        return
    else:
        controlador = PeliculaControlador(modelo, vista)
        controlador.ejecutar()
    finally:
        vista.info("Programa finalizado.")


if __name__ == "__main__":
    main()
