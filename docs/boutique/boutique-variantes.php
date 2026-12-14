<?php
/**
 * Plugin Name: Boutique – variantes Matière × Couleur
 * Description: Les fiches ont une trentaine de variantes (tirées du stock PrintLab).
 *  - On les envoie toutes à la page (WooCommerce s'arrête à 30) pour que seules les couleurs de la matière choisie s'affichent.
 *  - Les matières restent toujours visibles : en choisir une autre efface la couleur si elle n'y existe pas.
 */
if (!defined('ABSPATH')) exit;
add_filter('woocommerce_ajax_variation_threshold', function () { return 200; });

add_action('wp_footer', function () {
    if (!is_product()) return; ?>
<style>
.woo-variation-swatches .variable-items-wrapper[data-attribute_name="attribute_pa_matiere"] .variable-item.disabled{display:inline-flex!important;visibility:visible!important;opacity:1!important;transform:none!important;font-size:16px!important;width:auto!important;height:30px!important;min-width:30px!important;padding:2px!important;margin:4px!important;pointer-events:auto!important;cursor:pointer}
.woo-variation-swatches .variable-items-wrapper[data-attribute_name="attribute_pa_matiere"] .variable-item.disabled:before,
.woo-variation-swatches .variable-items-wrapper[data-attribute_name="attribute_pa_matiere"] .variable-item.disabled:after{display:none!important}
.woo-variation-swatches .variable-items-wrapper[data-attribute_name="attribute_pa_matiere"] .variable-item.disabled .variable-item-contents,
.woo-variation-swatches .variable-items-wrapper[data-attribute_name="attribute_pa_matiere"] .variable-item.disabled span{opacity:1!important;filter:none!important}
.woo-variation-swatches .variable-items-wrapper[data-attribute_name="attribute_pa_matiere"] .variable-item.disabled .variable-item-contents:before{display:none!important;background-image:none!important}
</style>
<script>
document.addEventListener('click', function (e) {
  var li = e.target.closest('ul[data-attribute_name="attribute_pa_matiere"] li.variable-item.disabled');
  if (!li) return;
  e.preventDefault(); e.stopImmediatePropagation();
  var form = li.closest('form.variations_form'), $ = window.jQuery;
  var col = form.querySelector('select[name="attribute_pa_couleur"]'), mat = form.querySelector('select[name="attribute_pa_matiere"]');
  $(col).val('').trigger('change');
  setTimeout(function () { $(mat).val(li.dataset.value).trigger('change'); }, 30);
}, true);
</script>
<?php });
