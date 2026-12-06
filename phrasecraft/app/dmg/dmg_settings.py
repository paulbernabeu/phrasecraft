# dmgbuild settings for the PhraseCraft DMG (window layout drawn on background.tiff by make_background.py).
# build_app.sh: uvx dmgbuild -s dmg_settings.py -D app=<PhraseCraft.app> -D dir=<this folder> "PhraseCraft <version>" <out.dmg>
import os
HERE = defines['dir']                                                     # noqa: F821 (given by dmgbuild)
app = defines['app']                                                     # noqa: F821 (given by dmgbuild)
help_txt = os.path.join(HERE, 'Help - Aide - Ayuda.txt')
files = [app, help_txt]
symlinks = {'Applications': '/Applications'}
filesystem, format = 'APFS', 'ULFO'
background = os.path.join(HERE, 'background.tiff')
window_rect = ((200, 120), (720, 598))   # 570 of content + the title bar
default_view, show_status_bar, show_tab_view, show_toolbar, show_pathbar, show_sidebar = 'icon-view', False, False, False, False, False
icon_size, text_size = 80, 12
icon_locations = {'PhraseCraft.app': (180, 115), 'Applications': (540, 115), 'Help - Aide - Ayuda.txt': (360, 210)}
hide_extensions = ['PhraseCraft.app']
