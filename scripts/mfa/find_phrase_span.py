from praatio import textgrid
from pathlib import Path

def find_phrase_span(text_grid : Path):
    grid = textgrid.openTextgrid(
        text_grid.as_posix(),
        includeEmptyIntervals=False,
    )
    
