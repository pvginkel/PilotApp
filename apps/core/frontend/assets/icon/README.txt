ATC tower - two render variants

Open ATC-tower.blend. Choose Tower - Blue Background or Tower - White Background in Blender's Scene selector (top right). Numpad 0 shows the shared camera; F12 renders the selected scene.

To render both: save your Blender changes, then double-click render_both.cmd in this folder. Keep render_both.py and ATC-tower.blend beside it. Outputs are tower-blue-{size}.png and tower-white-{size}.png at 512, 384, 192, and 96 pixels square, and tower-blue-512-maskable.png: the blue tile full-bleed at 512 pixels with the tower at 0.8 of its size, for launchers that crop an app's icon to their own shape. The launcher uses this computer's installed Blender.

Inside Blender, you can also open render_both.py in the Scripting workspace (Text > Open) and click Run Script.

The page has the renders as they are, each a copy in frontend/public/ under the name that it is asked for by: favicon.png is tower-blue-384.png, icon-192.png tower-blue-192.png, icon-512.png tower-blue-512.png, icon-512-maskable.png tower-blue-512-maskable.png, logo.png tower-white-96.png, which a bar shows at 32 pixels, and badge.png tower-badge-96.png. Copy a new render there and commit both: frontend/tests/support/icons.test.ts is red while they differ. The names stay, since an installed Pilot asks for them.

A notification's badge, the icon Android shows in the status bar, is no Blender render: tower-badge.svg is the tower's silhouette, white on nothing, and tower-badge-96.png is that drawing at its own 96 pixels square. Android draws the badge's alpha alone, in the bar's colour. After an edit of the drawing, export it again at 96 pixels on a transparent ground, in a browser or in Inkscape.

Edit the original tower in Tower - Blue Background. Mesh data is shared with the white version; placement follows the original through constraints. Both scenes use the same camera and lights. Materials and visible world backgrounds are independent.

Mesh edits update both variants. Adding/removing objects or changing modifiers requires updating the other variant too. Avoid deleting the original objects: the white objects follow them.

Backgrounds are exact solid sRGB #568ed2 and #ffffff, independent of lighting and camera orientation. Standard color management and disabled dithering preserve these colors.

Rounded corners: both outputs use transparent PNG corners with radius 15% of the shorter side (76.8 pixels at 512 square). The script refreshes the mask for each scene's output dimensions. Saved masks also work with F12 at the current size; rerun the script after changing resolution.

