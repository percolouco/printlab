<?php
/**
 * Plugin Name: Boutique – nuancier « Nos couleurs »
 * Description: Style de la page /nos-couleurs/ (générée par PrintLab depuis le stock de bobines) et lien « Choisir sa couleur »
 * sur les fiches produit : le nuancier s'ouvre dans une fenêtre, un clic sur une pastille choisit matière + couleur.
 */
if (!defined('ABSPATH')) exit;

function boutique_couleurs_css() { ?>
<style>
.pl-palette{--pl-b:#e6e1da}
.pl-intro{color:#555;font-size:.95em}
.pl-mat{margin:1.6em 0 0}
.pl-mat h2{font-size:1.25em;margin:0 0 .2em;display:flex;align-items:baseline;gap:.6em}
.pl-mat h2 span{font-size:.7em;color:#888;font-weight:400}
.pl-mat-txt{margin:0 0 .8em;color:#666;font-size:.9em}
.pl-grid{list-style:none!important;margin:0!important;padding:0!important;display:grid;grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:12px}
.pl-col{border:1px solid var(--pl-b);border-radius:10px;padding:12px 8px 10px;text-align:center;background:#fff;display:flex;flex-direction:column;align-items:center;gap:4px}
.pl-col strong{font-size:.88em;line-height:1.2}
.pl-col small{font-size:.7em;color:#999;line-height:1.2}
.pl-photo{display:block;width:100%;max-width:150px;height:auto;aspect-ratio:1;object-fit:cover;border-radius:8px;margin:-4px 0 4px}
.pl-grid{grid-template-columns:repeat(auto-fill,minmax(140px,1fr))!important}
.pl-chip{position:relative;display:block;width:62px;height:62px;border-radius:50%;box-shadow:inset 0 0 0 1px rgba(0,0,0,.14),0 2px 5px rgba(0,0,0,.18);overflow:hidden;margin-bottom:4px}
.pl-chip:after{content:"";position:absolute;inset:0;border-radius:50%}
.pl-basic:after{background:radial-gradient(circle at 32% 28%,rgba(255,255,255,.55),rgba(255,255,255,0) 42%),radial-gradient(circle at 70% 80%,rgba(0,0,0,.18),rgba(0,0,0,0) 55%)}
.pl-matte:after{background:radial-gradient(circle at 35% 30%,rgba(255,255,255,.18),rgba(255,255,255,0) 55%),radial-gradient(circle at 70% 80%,rgba(0,0,0,.12),rgba(0,0,0,0) 60%)}
.pl-silk:after{background:conic-gradient(from 200deg,rgba(255,255,255,0),rgba(255,255,255,.65) 12%,rgba(255,255,255,0) 26%,rgba(0,0,0,.25) 45%,rgba(255,255,255,0) 60%,rgba(255,255,255,.5) 78%,rgba(255,255,255,0) 90%)}
.pl-marble:after{background:radial-gradient(circle at 20% 30%,rgba(0,0,0,.55) 0 1.5px,transparent 2px),radial-gradient(circle at 62% 22%,rgba(0,0,0,.4) 0 1px,transparent 1.5px),radial-gradient(circle at 45% 60%,rgba(0,0,0,.5) 0 2px,transparent 2.5px),radial-gradient(circle at 78% 66%,rgba(0,0,0,.35) 0 1px,transparent 1.5px),radial-gradient(circle at 30% 80%,rgba(0,0,0,.45) 0 1.2px,transparent 1.7px),radial-gradient(circle at 85% 40%,rgba(0,0,0,.4) 0 1.3px,transparent 1.8px),radial-gradient(circle at 32% 28%,rgba(255,255,255,.35),rgba(255,255,255,0) 45%);background-size:22px 22px,17px 17px,26px 26px,13px 13px,19px 19px,23px 23px,100% 100%}
.pl-sparkle:after,.pl-galaxy:after{background:radial-gradient(circle at 25% 35%,#fff 0 .8px,transparent 1.2px),radial-gradient(circle at 70% 60%,#fff 0 .7px,transparent 1px);background-size:11px 11px,9px 9px}
.pl-translucent{opacity:.75}
.boutique-choisir-couleur{display:block;width:max-content;margin:.5em 0 .3em;font-size:.92em;font-weight:500}
.pl-dialog .pl-mat{scroll-margin-top:64px}
dialog.pl-dialog{border:0;border-radius:12px;padding:0;max-width:min(880px,94vw);width:100%;max-height:88vh;box-shadow:0 20px 60px rgba(0,0,0,.35)}
dialog.pl-dialog::backdrop{background:rgba(20,20,20,.55)}
.pl-dialog-head{position:sticky;top:0;background:#fff;display:flex;justify-content:space-between;align-items:center;padding:14px 20px;border-bottom:1px solid #eee;z-index:2}
.pl-dialog-head h3{margin:0;font-size:1.15em}
.pl-dialog-head button{background:none;border:0;font-size:1.6em;line-height:1;cursor:pointer;color:#555;padding:0 4px}
.pl-dialog-body{padding:4px 20px 22px}
.pl-dialog .pl-col{cursor:pointer;transition:border-color .15s,transform .15s}
.pl-dialog .pl-col:hover{border-color:var(--bt-accent,#5AD3A1);transform:translateY(-2px)}
.pl-dialog .pl-col.pl-current{border-color:#222;box-shadow:0 0 0 1px #222}
</style>
<?php }

add_action('wp_head', function () {
    if (is_page('nos-couleurs') || is_product()) boutique_couleurs_css();
});

add_action('wp_footer', function () {
    if (!is_product()) return;
    $page = get_page_by_path('nos-couleurs');
    if (!$page || $page->post_status !== 'publish') return;
    global $product;
    if (!$product || !$product->is_type('variable') || !array_key_exists('pa_couleur', $product->get_variation_attributes())) return; ?>
<dialog class="pl-dialog" id="pl-dialog" aria-label="Choisir sa couleur">
  <div class="pl-dialog-head"><h3>Choisir sa couleur</h3><button type="button" aria-label="Fermer" onclick="this.closest('dialog').close()">×</button></div>
  <div class="pl-dialog-body"><?php echo $page->post_content; ?></div>
</dialog>
<script>
(function () {
  var dlg = document.getElementById('pl-dialog'), $ = window.jQuery;
  var ul = document.querySelector('ul[data-attribute_name="attribute_pa_couleur"]');
  if (!dlg || !ul) return;
  var form = ul.closest('form.variations_form');
  var avail = {};   // combinaisons qui existent sur CETTE fiche
  JSON.parse(form.dataset.product_variations || '[]').forEach(function (v) {
    if (v.is_in_stock) avail[v.attributes.attribute_pa_matiere + '|' + v.attributes.attribute_pa_couleur] = 1;
  });
  dlg.querySelectorAll('.pl-col').forEach(function (li) {
    if (!avail[li.dataset.matiere + '|' + li.dataset.couleur]) li.remove();
  });
  dlg.querySelectorAll('.pl-mat').forEach(function (s) {
    var n = s.querySelectorAll('.pl-col').length, sp = s.querySelector('h2 span');
    if (!n) s.remove(); else if (sp) sp.textContent = n + ' <?php echo esc_js(bt_txt('couleur')); ?>' + (n > 1 ? 's' : '');
  });
  var a = document.createElement('a');
  a.href = '<?php echo esc_url(home_url('/nos-couleurs/')); ?>'; a.className = 'boutique-choisir-couleur'; a.textContent = '<?php echo esc_js(bt_txt('Choisir sa couleur ›')); ?>';
  ul.parentNode.insertBefore(a, ul.nextSibling);
  a.addEventListener('click', function (e) {
    e.preventDefault();
    var m = form.querySelector('select[name="attribute_pa_matiere"]').value, c = form.querySelector('select[name="attribute_pa_couleur"]').value;
    dlg.querySelectorAll('.pl-col').forEach(function (li) { li.classList.toggle('pl-current', li.dataset.matiere === m && li.dataset.couleur === c); });
    dlg.showModal();
    var sec = m && dlg.querySelector('.pl-mat[data-matiere="' + m + '"]');
    if (sec) sec.scrollIntoView({block: 'start'});
  });
  dlg.addEventListener('click', function (e) {
    if (e.target === dlg) return dlg.close();
    var li = e.target.closest('.pl-col'); if (!li) return;
    var ms = form.querySelector('select[name="attribute_pa_matiere"]'), cs = form.querySelector('select[name="attribute_pa_couleur"]');
    $(cs).val('').trigger('change');
    $(ms).val(li.dataset.matiere).trigger('change');
    setTimeout(function () { $(cs).val(li.dataset.couleur).trigger('change'); dlg.close(); }, 40);
  });
})();
</script>
<?php });
