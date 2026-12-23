"""
Estilo común de los gráficos que genera el pipeline.

La paleta categórica (azul, naranja, aqua) se validó para los tres tipos de
daltonismo con todos los pares en juego, así que los tres colores se pueden
usar juntos incluso en una dispersión. El gris es solo de contexto (órdenes
normales, líneas de referencia) y nunca identifica una serie por sí solo.
"""

from matplotlib.axes import Axes
from matplotlib.figure import Figure

COLOR_FONDO        = "#ffffff"
COLOR_TEXTO        = "#191919"
COLOR_TEXTO_SUAVE  = "#666666"
COLOR_REJILLA      = "#e7e7e7"
COLOR_EJE          = "#c2c2c2"
COLOR_SERIE_1      = "#257de0"   # azul: montos y valores observados
COLOR_SERIE_2      = "#f47230"   # naranja: pronósticos y órdenes atípicas
COLOR_SERIE_3      = "#00b894"   # aqua: tercera serie cuando hace falta
COLOR_REFERENCIA   = "#9e9e9e"   # gris de contexto
COLOR_ACENTO       = COLOR_SERIE_2


def crear_figura(ancho: float = 10, alto: float = 6) -> tuple[Figure, Axes]:
    """
    Crea una figura con el fondo, la rejilla y los ejes del estilo común.

    La figura se crea con Figure, fuera de pyplot. Así no queda registrada en
    el estado global de pyplot, no necesita un backend con ventana y el
    recolector de basura libera su memoria cuando deja de usarse, sin llamar
    a plt.close.

    Args:
        ancho: Ancho de la figura en pulgadas.
        alto: Alto de la figura en pulgadas.

    Returns:
        La figura y sus ejes.
    """
    figura = Figure(figsize=(ancho, alto), facecolor=COLOR_FONDO)
    ejes = figura.subplots()
    ejes.set_facecolor(COLOR_FONDO)

    # Ejes y rejilla en tonos suaves para que los datos sean lo primero que se lee
    for lado in ["top", "right"]:
        ejes.spines[lado].set_visible(False)
    for lado in ["left", "bottom"]:
        ejes.spines[lado].set_color(COLOR_EJE)

    ejes.tick_params(colors=COLOR_TEXTO_SUAVE, labelsize=9)
    ejes.grid(True, color=COLOR_REJILLA, linewidth=0.8)
    ejes.set_axisbelow(True)
    return figura, ejes


def titular(ejes: Axes, titulo: str, subtitulo: str) -> None:
    """
    Escribe el título y un subtítulo explicativo alineados a la izquierda.

    Args:
        ejes: Ejes del gráfico.
        titulo: Título principal.
        subtitulo: Línea que explica cómo leer el gráfico.
    """
    ejes.set_title(subtitulo, loc="left", fontsize=10, color=COLOR_TEXTO_SUAVE, pad=10)
    ejes.figure.suptitle(titulo, x=ejes.get_position().x0, ha="left", fontsize=13, color=COLOR_TEXTO)
