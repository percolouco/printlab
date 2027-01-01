<?php
/**
 * Plugin Name: Boutique — style noir / blanc / menthe + thème clair/sombre
 * Description: Polices auto-hébergées (Bricolage Grotesque, Geist), palette noir + blanc, menthe en accent (bloc « couleurs » de style.css),
 *              motif « lignes de couche », et bouton clair/sombre dans le header (suit l'OS par défaut).
 */
if (!defined('ABSPATH')) exit;

/* Thème appliqué avant le premier rendu (pas de flash) : choix mémorisé, sinon préférence de l'OS. */
add_action('wp_head', function () {
    echo "<script>(function(){try{var t=localStorage.getItem('bt-theme');}catch(e){}"
       . "if(t!=='dark'&&t!=='light')t=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';"
       . "document.documentElement.setAttribute('data-theme',t);})();</script>\n"
       . "<meta name=\"color-scheme\" content=\"light dark\">\n";
}, 0);

add_action('wp_head', function () {
    $f = WPMU_PLUGIN_URL . '/boutique-style/fonts/';
    $faces = [
        ['Bricolage Grotesque', 'bricolage-grotesque', [600, 800]],
        ['Geist', 'geist', [400, 500, 600]],
    ];
    echo "<style id=\"boutique-style\">\n";
    foreach ($faces as [$fam, $slug, $weights]) {
        foreach ($weights as $w) {
            foreach (['latin-ext' => 'U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF',
                      'latin' => 'U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD'] as $sub => $range) {
                printf("@font-face{font-family:'%s';font-style:normal;font-weight:%d;font-display:swap;src:url(%s%s-%s-%d.woff2) format('woff2');unicode-range:%s}\n",
                    $fam, $w, $f, $slug, $sub, $w, $range);
            }
        }
    }
    echo file_get_contents(__DIR__ . '/boutique-style/style.css');
    echo "</style>\n";
}, 99);

/* Texte écrit par le JavaScript : traduit si la boutique a une version anglaise (fonction bt_t), sinon laissé en français. */
if (!function_exists('bt_txt')) { function bt_txt($s) { return function_exists('bt_t') ? bt_t($s) : $s; } }

/* Bouton clair/sombre, placé dans le header (ordinateur et mobile). */
add_action('wp_footer', function () { ?>
<script>
(function(){
  var root=document.documentElement, KEY='bt-theme', mq=matchMedia('(prefers-color-scheme: dark)');
  function set(t,save){root.setAttribute('data-theme',t);if(save){try{localStorage.setItem(KEY,t);}catch(e){}}
    document.querySelectorAll('.bt-theme-switch').forEach(function(b){b.setAttribute('aria-pressed',t==='dark');
      b.title=t==='dark'?'<?php echo esc_js(bt_txt('Passer en thème clair')); ?>':'<?php echo esc_js(bt_txt('Passer en thème sombre')); ?>';});}
  function btn(){var b=document.createElement('button');b.type='button';b.className='bt-theme-switch';
    b.setAttribute('aria-label','<?php echo esc_js(bt_txt('Basculer entre thème clair et sombre')); ?>');
    b.innerHTML='<span class="bt-sun" aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4.2"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/></svg></span>'
      +'<span class="bt-track"><span class="bt-thumb"></span></span>'
      +'<span class="bt-moon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M20.5 14.2A8.5 8.5 0 0 1 9.8 3.5a8.5 8.5 0 1 0 10.7 10.7z"/></svg></span>';
    b.addEventListener('click',function(){set(root.getAttribute('data-theme')==='dark'?'light':'dark',true);});return b;}
  [['.site-main-header-wrap .site-header-main-section-right','desk'],['.site-mobile-header-wrap .site-header-main-section-right','mob']].forEach(function(p){
    var s=document.querySelector(p[0]);if(!s)return;var w=document.createElement('div');
    w.className='site-header-item bt-theme-item bt-'+p[1];w.appendChild(btn());
    if(p[1]==='mob')s.insertBefore(w,s.firstChild);else s.appendChild(w);});
  set(root.getAttribute('data-theme')||'light',false);
  /* Tant que le visiteur n'a rien choisi, on suit l'OS en direct. */
  mq.addEventListener&&mq.addEventListener('change',function(e){var t;try{t=localStorage.getItem(KEY);}catch(x){}
    if(t!=='dark'&&t!=='light')set(e.matches?'dark':'light',false);});
})();
</script>
<?php }, 99);
