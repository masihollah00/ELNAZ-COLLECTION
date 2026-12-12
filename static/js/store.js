const state = {
  category:"all", search:"", sort:"newest", page:1, pages:1, products:[],
  cart:loadCart(), favorites:loadFavorites(), compare:loadCompare(), favoritesOnly:false,
  minPrice:"", maxPrice:"", availability:"all", discountOnly:false
};
const $ = (id) => document.getElementById(id);
const faNumber = (value) => Number(value || 0).toLocaleString("fa-IR");
const money = (value) => faNumber(value) + " تومان";
function readStorage(key,fallback){try{const value=JSON.parse(localStorage.getItem(key)||"null");return value??fallback}catch{return fallback}}
function loadCart(){const rows=readStorage("elnaz-cart",[]);if(!Array.isArray(rows))return [];return rows.map(x=>({product_id:Number(x?.product_id),title:String(x?.title||"محصول").slice(0,220),price_toman:Number(x?.price_toman),image_url:String(x?.image_url||"").slice(0,1000),quantity:Math.min(20,Math.max(1,Math.floor(Number(x?.quantity)||1))),size:String(x?.size||"").slice(0,80),color:String(x?.color||"").slice(0,80)})).filter(x=>Number.isSafeInteger(x.product_id)&&x.product_id>0&&Number.isFinite(x.price_toman)&&x.price_toman>=0)}
function loadFavorites(){const ids=readStorage("elnaz-favorites",[]);return Array.isArray(ids)?[...new Set(ids.map(Number).filter(x=>Number.isSafeInteger(x)&&x>0))]:[]}
function loadCompare(){const ids=readStorage("elnaz-compare",[]);return Array.isArray(ids)?[...new Set(ids.map(Number).filter(x=>Number.isSafeInteger(x)&&x>0))].slice(0,4):[]}
function saveCompare(){try{localStorage.setItem("elnaz-compare",JSON.stringify(state.compare))}catch{}renderCompareCount();renderProducts()}
function saveCart(){try{localStorage.setItem("elnaz-cart",JSON.stringify(state.cart))}catch{}renderCart();if($("checkoutDialog")?.open)renderCheckoutReview()}
function saveFavorites(){try{localStorage.setItem("elnaz-favorites",JSON.stringify(state.favorites))}catch{}if(state.favoritesOnly){state.page=1;state.products=[];loadProducts()}else renderProducts();renderFavoriteCount()}
function escapeHtml(value){return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function renderFavoriteCount(){$("favoriteCount").textContent=faNumber(state.favorites.length);$("favoritesToggle").classList.toggle("active",state.favoritesOnly)}
function renderCompareCount(){$("compareCount").textContent=faNumber(state.compare.length);$("compareToggle").classList.toggle("active",state.compare.length>0)}
function updateCatalogFilterSummary(total){
  const active=[];
  if(state.search)active.push("جست‌وجو: "+state.search);
  if(state.minPrice!=="")active.push("از "+faNumber(state.minPrice)+" تومان");
  if(state.maxPrice!=="")active.push("تا "+faNumber(state.maxPrice)+" تومان");
  if(state.availability==="in_stock")active.push("فقط موجود");
  if(state.availability==="out_of_stock")active.push("فقط ناموجود");
  if(state.discountOnly)active.push("تخفیف‌دار");
  if(state.category!=="all")active.push(({women:"زنانه",men:"مردانه",underwear:"لباس زیر",hair_accessories:"اکسسوری مو"}[state.category]||"دسته‌بندی"));
  $("catalogFilterSummary").textContent=(active.length?active.join(" · ")+" — ":"بدون فیلتر اضافی — ")+faNumber(total)+" نتیجه";
}
function applyCatalogFilters(){
  state.minPrice=$("minPrice").value.trim();
  state.maxPrice=$("maxPrice").value.trim();
  state.availability=$("availabilityFilter").value;
  state.discountOnly=$("discountOnly").checked;
  if(state.minPrice&&state.maxPrice&&Number(state.minPrice)>Number(state.maxPrice)){
    const oldMin=state.minPrice;state.minPrice=state.maxPrice;state.maxPrice=oldMin;
    $("minPrice").value=state.minPrice;$("maxPrice").value=state.maxPrice;
  }
  state.page=1;state.products=[];loadProducts();
}
function clearCatalogFilters(){
  state.search="";state.minPrice="";state.maxPrice="";state.availability="all";state.discountOnly=false;
  state.category="all";state.sort="newest";state.favoritesOnly=false;state.page=1;state.products=[];
  $("searchInput").value="";$("minPrice").value="";$("maxPrice").value="";
  $("availabilityFilter").value="all";$("discountOnly").checked=false;$("sortSelect").value="newest";
  document.querySelectorAll(".category-tab").forEach(b=>b.classList.toggle("active",b.dataset.category==="all"));
  renderFavoriteCount();loadProducts();
}
let catalogRequestVersion=0;
async function loadProducts(append=false){
  const requestVersion=++catalogRequestVersion;
  const grid=$("productGrid");
  if(!append)grid.innerHTML='<div class="catalog-empty"><span class="empty-mark">EC</span><h3>در حال دریافت مجموعه...</h3></div>';
  const params=new URLSearchParams({page:String(state.page),per_page:"24",sort:state.sort});
  if(state.favoritesOnly)params.set("ids",state.favorites.join(","));
  if(state.category!=="all")params.set("category",state.category);
  if(state.search)params.set("q",state.search);
  if(state.minPrice!=="")params.set("min_price",state.minPrice);
  if(state.maxPrice!=="")params.set("max_price",state.maxPrice);
  if(state.availability!=="all")params.set("availability",state.availability);
  if(state.discountOnly)params.set("discount_only","1");
  try{
    const response=await fetch("/api/v1/products?"+params.toString());
    if(requestVersion!==catalogRequestVersion)return;
    if(!response.ok)throw new Error("catalog");
    const data=await response.json();if(requestVersion!==catalogRequestVersion)return;state.pages=data.pages;state.products=append?state.products.concat(data.items):data.items;
    renderProducts();$("resultCount").textContent=faNumber(data.total)+" محصول";
    updateCatalogFilterSummary(data.total);
    $("loadMore").hidden=state.page>=state.pages;
  }catch{
    if(requestVersion!==catalogRequestVersion)return;
    grid.innerHTML='<div class="catalog-empty"><span class="empty-mark">EC</span><h3>ارتباط با فروشگاه برقرار نشد</h3><p>لطفاً اتصال اینترنت را بررسی و دوباره تلاش کنید.</p><button class="text-button" id="retryProducts">تلاش دوباره ←</button></div>';
    $("retryProducts")?.addEventListener("click",()=>loadProducts());
  }
}
let heroHighlightsReady=false;
function renderHeroHighlights(){
  const target=$("heroFeatureProducts"),fallback=$("heroVisualFallback");
  if(!target||heroHighlightsReady)return;
  const featured=state.products.filter(p=>p&&p.image_url&&Number.isSafeInteger(Number(p.id))).slice(0,3);
  if(!featured.length)return;
  target.dataset.count=String(featured.length);
  target.innerHTML=featured.map((p,index)=>'<button type="button" class="hero-product hero-product-'+(index+1)+'" data-hero-product="'+Number(p.id)+'" aria-label="مشاهده '+escapeHtml(p.title)+'"><img src="'+escapeHtml(p.image_url)+'" alt="'+escapeHtml(p.title)+'" '+(index===0?'fetchpriority="high" loading="eager"':'loading="lazy"')+' decoding="async"><span>'+escapeHtml(p.title)+'</span><small>'+money(p.price_toman)+'</small></button>').join("");
  target.querySelectorAll("[data-hero-product]").forEach(button=>button.addEventListener("click",()=>openProduct(Number(button.dataset.heroProduct))));
  if(fallback)fallback.hidden=true;
  heroHighlightsReady=true;
}
function renderProducts(){
  renderHeroHighlights();
  const grid=$("productGrid");
  const shown=state.favoritesOnly?state.products.filter(p=>state.favorites.includes(p.id)):state.products;
  if(!shown.length){
    grid.innerHTML='<div class="catalog-empty"><span class="empty-mark">EC</span><h3>'+(state.favoritesOnly?"هنوز محصولی را ذخیره نکرده‌اید":"هنوز محصولی در این دسته ثبت نشده است")+'</h3><p>'+(state.favoritesOnly?"با انتخاب نشان قلب، محصولات دلخواهتان اینجا می‌مانند.":"پس از تأیید و ثبت کالاها، مجموعه در همین‌جا نمایش داده می‌شود.")+'</p></div>';
    return;
  }
  const labels={women:"زنانه",men:"مردانه",underwear:"لباس زیر",hair_accessories:"اکسسوری مو",kids:"لباس زیر",accessories:"اکسسوری"};
  grid.innerHTML=shown.map(p=>{
    const discount=p.compare_at_toman>p.price_toman?Math.round((1-p.price_toman/p.compare_at_toman)*100):0;
    const saved=state.favorites.includes(p.id),compared=state.compare.includes(p.id);
    return '<article class="product-card">'+
      '<div class="product-visual">'+
        '<button class="product-image detail-open" data-id="'+p.id+'" aria-label="مشاهده جزئیات '+escapeHtml(p.title)+'">'+(p.image_url?'<img loading="lazy" src="'+escapeHtml(p.image_url)+'" alt="'+escapeHtml(p.title)+'">':'<span class="product-placeholder">ELNAZ<small>COLLECTION</small></span>')+'</button>'+
        '<span class="product-category-chip">'+escapeHtml(labels[p.category]||"مجموعه")+'</span>'+
        (discount?'<span class="product-discount">٪'+faNumber(discount)+' تخفیف</span>':"")+
        '<div class="product-quick-actions"><button class="favorite-product '+(saved?"saved":"")+'" data-favorite="'+p.id+'" aria-label="افزودن به علاقه‌مندی‌ها" aria-pressed="'+saved+'">'+(saved?"♥":"♡")+'</button><button class="compare-product '+(compared?"selected":"")+'" data-compare="'+p.id+'" aria-label="افزودن به مقایسه" aria-pressed="'+compared+'">⇄</button></div>'+
      '</div>'+
      '<div class="product-info"><div class="product-card-overline"><span>ELNAZ EDIT</span><span>'+(p.stock_quantity>0?"موجود":"ناموجود")+'</span></div>'+
      '<h3><a class="product-title-button" href="/product/'+encodeURIComponent(p.slug)+'">'+escapeHtml(p.title)+'</a></h3>'+
      '<div class="product-meta"><span class="product-price">'+(p.compare_at_toman>p.price_toman?'<del>'+money(p.compare_at_toman)+'</del>':"")+'<strong>'+money(p.price_toman)+'</strong></span><button class="add-to-cart" '+(p.stock_quantity>0?'':'disabled')+' data-id="'+p.id+'">'+(p.stock_quantity>0?'افزودن به سبد':'ناموجود')+' <b>←</b></button></div></div></article>';
  }).join("");
  grid.querySelectorAll(".add-to-cart").forEach(b=>b.addEventListener("click",()=>addToCart(Number(b.dataset.id))));
  grid.querySelectorAll(".detail-open").forEach(b=>b.addEventListener("click",()=>openProduct(Number(b.dataset.id))));
  grid.querySelectorAll("[data-favorite]").forEach(b=>b.addEventListener("click",()=>toggleFavorite(Number(b.dataset.favorite))));
  grid.querySelectorAll("[data-compare]").forEach(b=>b.addEventListener("click",()=>toggleCompare(Number(b.dataset.compare))));
}
function toggleFavorite(id){state.favorites=state.favorites.includes(id)?state.favorites.filter(x=>x!==id):[...state.favorites,id];saveFavorites()}
function toggleCompare(id){if(state.compare.includes(id))state.compare=state.compare.filter(x=>x!==id);else if(state.compare.length>=4){alert("حداکثر ۴ محصول را می‌توانید مقایسه کنید.");return}else state.compare.push(id);saveCompare()}
function addToCart(id,options={}){
  const product=state.products.find(p=>p.id===id);if(!product)return;
  const row=state.cart.find(x=>x.product_id===id&&x.size===(options.size||"")&&x.color===(options.color||""));
  if(row){if(row.quantity>=Math.min(20,product.stock_quantity)){alert("تعداد درخواستی از موجودی فعلی بیشتر است.");return}row.quantity++}else state.cart.push({product_id:id,title:product.title,price_toman:product.price_toman,image_url:product.image_url||"",quantity:1,size:options.size||"",color:options.color||""});
  saveCart();openCart();
}
let productDialogRequestVersion=0;
async function openProduct(id){
  const requestVersion=++productDialogRequestVersion;
  const dialog=$("productDialog"),content=$("productDetailContent");
  $("detailTitle").textContent="در حال دریافت...";
  content.innerHTML='<p class="cart-empty">در حال بارگذاری اطلاعات محصول...</p>';
  dialog.showModal();
  try{
    const response=await fetch("/api/v1/products/"+id);
    if(!response.ok)throw new Error("محصول در دسترس نیست.");
    const p=await response.json();if(requestVersion!==productDialogRequestVersion)return;$("detailTitle").textContent=p.title;
    const sizes=p.variants?.sizes||[],colors=p.variants?.colors||[];
    const gallery=[...new Set([p.image_url,...(p.gallery||[])].filter(Boolean))].slice(0,12);const image=gallery[0]||"";
    content.innerHTML='<div class="detail-layout"><div><div class="detail-image">'+(image?'<img id="detailMainImage" src="'+escapeHtml(image)+'" alt="'+escapeHtml(p.title)+'">':'<span class="product-placeholder">ELNAZ</span>')+'</div><div class="detail-thumbnails">'+gallery.map((url,i)=>'<button type="button" data-image-index="'+i+'" aria-label="نمایش تصویر '+(i+1)+'"><img src="'+escapeHtml(url)+'" alt=""></button>').join("")+'</div></div><div class="detail-copy"><p class="eyebrow">'+({women:"WOMEN",men:"MEN",kids:"UNDERWEAR",underwear:"UNDERWEAR",hair_accessories:"HAIR ACCESSORIES"}[p.category]||"COLLECTION")+'</p><h3>'+escapeHtml(p.title)+'</h3><p class="detail-sku">شناسه کالا: '+escapeHtml(p.sku)+'</p><p class="detail-description">'+escapeHtml(p.description||"توضیحی برای این محصول ثبت نشده است.")+'</p><strong class="detail-price">'+(p.compare_at_toman>p.price_toman?'<del>'+money(p.compare_at_toman)+'</del> ':'')+money(p.price_toman)+'</strong><p class="detail-stock">'+(p.is_available?"موجود · "+faNumber(p.stock_quantity)+" عدد":"فعلاً ناموجود")+'</p>'+(sizes.length?'<label class="variant-field">انتخاب سایز<select id="detailSize" required><option value="">انتخاب کنید</option>'+sizes.map(x=>'<option value="'+escapeHtml(x)+'">'+escapeHtml(x)+'</option>').join("")+'</select></label>':"")+(colors.length?'<label class="variant-field">انتخاب رنگ<select id="detailColor" required><option value="">انتخاب کنید</option>'+colors.map(x=>'<option value="'+escapeHtml(x)+'">'+escapeHtml(x)+'</option>').join("")+'</select></label>':"")+'<button class="solid-button" id="detailAdd" '+(!p.is_available?"disabled":"")+'>'+(p.is_available?"افزودن به سبد خرید":"ناموجود")+'</button><p id="detailError" class="detail-error" role="status"></p></div></div>';
    content.querySelectorAll("[data-image-index]").forEach(b=>b.addEventListener("click",()=>{$("detailMainImage").src=gallery[Number(b.dataset.imageIndex)];content.querySelectorAll("[data-image-index]").forEach(x=>x.classList.toggle("active",x===b))}));
    $("detailAdd")?.addEventListener("click",()=>{
      const size=$("detailSize")?.value||"",color=$("detailColor")?.value||"";
      if(sizes.length&&!size){$("detailError").textContent="لطفاً سایز را انتخاب کنید.";return}
      if(colors.length&&!color){$("detailError").textContent="لطفاً رنگ را انتخاب کنید.";return}
      const existing=state.cart.find(x=>x.product_id===p.id&&x.size===size&&x.color===color);
      if(existing&&existing.quantity>=Math.min(20,p.stock_quantity)){$("detailError").textContent="تعداد درخواستی از موجودی فعلی بیشتر است.";return}
      const productInList=state.products.find(x=>x.id===p.id)||p;
      if(!state.products.some(x=>x.id===p.id))state.products.push(productInList);
      addToCart(p.id,{size,color});dialog.close();
    });
  }catch(error){if(requestVersion!==productDialogRequestVersion)return;content.innerHTML='<p class="cart-empty">'+escapeHtml(error.message||"دریافت اطلاعات محصول انجام نشد.")+'</p>'}
}
function renderCart(){
  const count=state.cart.reduce((n,x)=>n+Math.max(0,Number(x.quantity)||0),0),total=state.cart.reduce((n,x)=>n+(Number(x.price_toman)||0)*(Number(x.quantity)||0),0);
  $("cartCount").textContent=faNumber(count);$("cartTotal").textContent=money(total);
  $("cartItemKinds").textContent=faNumber(state.cart.length)+" نوع کالا";
  $("checkoutButton").disabled=!count;
  $("clearCartButton").hidden=!state.cart.length;
  $("cartItems").innerHTML=state.cart.length?state.cart.map(x=>{
    const stock=Number.isInteger(Number(x._current_stock))?Number(x._current_stock):null;
    const atLimit=stock!==null&&Number(x.quantity)>=stock;
    return '<article class="cart-row"><div class="cart-row-image">'+(x.image_url?'<img loading="lazy" src="'+escapeHtml(x.image_url)+'" alt="'+escapeHtml(x.title||"محصول")+'">':'<span>EC</span>')+'</div><div class="cart-row-main"><h4>'+escapeHtml(x.title||"محصول")+'</h4><p>'+money(x.price_toman)+(x.size?" · سایز "+escapeHtml(x.size):"")+(x.color?" · رنگ "+escapeHtml(x.color):"")+'</p><strong class="cart-line-total">'+money((Number(x.price_toman)||0)*(Number(x.quantity)||0))+'</strong><div class="quantity-control"><button type="button" data-action="minus" data-id="'+x.product_id+'" data-size="'+escapeHtml(x.size||"")+'" data-color="'+escapeHtml(x.color||"")+'" aria-label="کم کردن تعداد">−</button><span>'+faNumber(x.quantity)+'</span><button type="button" data-action="plus" data-id="'+x.product_id+'" data-size="'+escapeHtml(x.size||"")+'" data-color="'+escapeHtml(x.color||"")+'" aria-label="افزایش تعداد" '+(atLimit?'disabled':'')+'>+</button></div>'+(stock!==null?'<small class="cart-stock-note">'+(stock>0?'موجودی فعلی: '+faNumber(stock):'ناموجود')+'</small>':'')+'</div><button type="button" class="remove-item" data-action="remove" data-id="'+x.product_id+'" data-size="'+escapeHtml(x.size||"")+'" data-color="'+escapeHtml(x.color||"")+'" aria-label="حذف '+escapeHtml(x.title||"محصول")+'">حذف</button></article>';
  }).join(""):'<div class="cart-empty-state"><span class="empty-mark">EC</span><h3>سبد خرید هنوز خالی است</h3><p>محصول موردنظرت را از مجموعه انتخاب کن و به اینجا برگرد.</p><button type="button" class="text-button" id="continueShopping">مشاهده مجموعه ←</button></div>';
  $("cartItems").querySelectorAll("[data-action]").forEach(b=>b.addEventListener("click",()=>changeQuantity(Number(b.dataset.id),b.dataset.action,b.dataset.size,b.dataset.color)));
  $("continueShopping")?.addEventListener("click",()=>{closeCart();$("shop").scrollIntoView({behavior:"smooth"})});
  if($("checkoutDialog")?.open)renderCheckoutReview();
}
function renderCheckoutReview(){
  const count=state.cart.reduce((n,x)=>n+(Number(x.quantity)||0),0),total=state.cart.reduce((n,x)=>n+(Number(x.price_toman)||0)*(Number(x.quantity)||0),0);
  $("checkoutReviewCount").textContent=faNumber(count)+" قلم";$("checkoutReviewTotal").textContent=money(total);
  $("checkoutReviewItems").innerHTML=state.cart.length?state.cart.map(x=>'<div class="checkout-review-row"><span>'+escapeHtml(x.title||"محصول")+' × '+faNumber(x.quantity)+(x.size?" · "+escapeHtml(x.size):"")+(x.color?" · "+escapeHtml(x.color):"")+'</span><strong>'+money((Number(x.price_toman)||0)*(Number(x.quantity)||0))+'</strong></div>').join(""):'<p class="cart-empty">سبد خرید خالی است.</p>';
}
function changeQuantity(id,action,size="",color=""){
  const item=state.cart.find(x=>x.product_id===id&&x.size===(size||"")&&x.color===(color||""));if(!item)return;
  if(action==="remove"||action==="minus"&&item.quantity===1)state.cart=state.cart.filter(x=>x!==item);
  else if(action==="plus"){
    const product=state.products.find(x=>x.id===id),stock=Number.isInteger(Number(item._current_stock))?Number(item._current_stock):product?.stock_quantity;
    const limit=Number.isInteger(Number(stock))?Math.min(20,Math.max(0,Number(stock))):20;if(item.quantity<limit)item.quantity++;else return;
  }else if(action==="minus")item.quantity--;
  saveCart();
}
function clearCart(){
  if(!state.cart.length)return;
  if(!window.confirm("همه کالاهای سبد خرید حذف شوند؟"))return;
  state.cart=[];saveCart();
}
let cartReturnFocus=null;
function openCart(){
  cartReturnFocus=document.activeElement;
  $("cartDrawer").classList.add("open");$("drawerBackdrop").classList.add("open");
  $("cartDrawer").setAttribute("aria-hidden","false");$("cartToggle").setAttribute("aria-expanded","true");
  document.body.classList.add("cart-is-open");$("cartClose").focus();
}
function closeCart(){
  $("cartDrawer").classList.remove("open");$("drawerBackdrop").classList.remove("open");
  $("cartDrawer").setAttribute("aria-hidden","true");$("cartToggle").setAttribute("aria-expanded","false");
  document.body.classList.remove("cart-is-open");
  if(cartReturnFocus?.focus)cartReturnFocus.focus();
}
document.addEventListener("keydown",event=>{
  if(event.key==="Escape"&&$("cartDrawer").classList.contains("open"))closeCart();
  if(event.key==="Escape"&&$("mainNav").classList.contains("open")){$("mainNav").classList.remove("open");$("mobileMenu").setAttribute("aria-expanded","false");$("mobileMenu").focus()}
  if(event.key==="Tab"&&$("cartDrawer").classList.contains("open")){
    const focusable=[...$("cartDrawer").querySelectorAll('button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled])')];
    if(!focusable.length)return;
    const first=focusable[0],last=focusable[focusable.length-1];
    if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus()}
    else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus()}
  }
});
function chooseCategory(category){state.category=category;state.page=1;state.products=[];state.favoritesOnly=false;document.querySelectorAll(".category-tab").forEach(b=>b.classList.toggle("active",b.dataset.category===category));renderFavoriteCount();loadProducts()}
let searchTimer;
$("searchInput").addEventListener("input",e=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{state.search=e.target.value.trim();state.page=1;state.products=[];loadProducts()},350)});
$("searchInput").addEventListener("keydown",e=>{if(e.key==="Enter"){clearTimeout(searchTimer);state.search=e.target.value.trim();state.page=1;state.products=[];loadProducts()}});
$("sortSelect").addEventListener("change",e=>{state.sort=e.target.value;state.page=1;state.products=[];loadProducts()});
["minPrice","maxPrice","availabilityFilter","discountOnly"].forEach(id=>$(id).addEventListener(id==="discountOnly"||id==="availabilityFilter"?"change":"change",applyCatalogFilters));
$("clearCatalogFilters").addEventListener("click",clearCatalogFilters);
document.querySelectorAll(".category-tab").forEach(b=>b.addEventListener("click",()=>chooseCategory(b.dataset.category)));
document.querySelectorAll(".category-feature").forEach(b=>b.addEventListener("click",()=>{chooseCategory(b.dataset.category);$("shop").scrollIntoView({behavior:"smooth"});}));
document.querySelectorAll(".main-nav [data-category]").forEach(a=>a.addEventListener("click",()=>chooseCategory(a.dataset.category)));
$("loadMore").addEventListener("click",()=>{state.page++;loadProducts(true)});
$("favoritesToggle").addEventListener("click",()=>{
  state.favoritesOnly=!state.favoritesOnly;
  state.page=1;state.products=[];
  if(state.favoritesOnly){state.category="all";state.search="";$("searchInput").value="";$("sortSelect").value="newest";state.sort="newest"}
  loadProducts();renderFavoriteCount();
  $("shop").scrollIntoView({behavior:"smooth"});
});
$("cartToggle").addEventListener("click",openCart);$("cartClose").addEventListener("click",closeCart);$("drawerBackdrop").addEventListener("click",closeCart);$("clearCartButton").addEventListener("click",clearCart);
$("mobileMenu").addEventListener("click",()=>{const open=$("mainNav").classList.toggle("open");$("mobileMenu").setAttribute("aria-expanded",String(open));});
document.querySelectorAll("#mainNav a").forEach(link=>link.addEventListener("click",()=>{$("mainNav").classList.remove("open");$("mobileMenu").setAttribute("aria-expanded","false")}));
$("searchToggle").addEventListener("click",()=>{$("searchInput").focus();$("shop").scrollIntoView({behavior:"smooth"})});
$("detailClose").addEventListener("click",()=>$("productDialog").close());

$("compareToggle").addEventListener("click",()=>{$("compareDialog").showModal();renderCompare()});
$("compareClose").addEventListener("click",()=>$("compareDialog").close());
async function renderCompare(){
  const target=$("compareContent");
  if(!state.compare.length){target.innerHTML='<p class="cart-empty">برای مقایسه، از نشان ⇄ روی محصولات استفاده کنید.</p>';return}
  target.innerHTML='<p class="cart-empty">در حال آماده‌سازی مقایسه...</p>';
  const products=await Promise.all(state.compare.map(async id=>{try{const r=await fetch("/api/v1/products/"+id);return r.ok?await r.json():null}catch{return null}}));
  const rows=products.filter(Boolean);
  if(!rows.length){target.textContent="محصولی برای مقایسه در دسترس نیست.";return}
  target.innerHTML='<div class="compare-grid">'+rows.map(p=>'<article class="compare-card"><button type="button" class="compare-remove" data-remove-compare="'+p.id+'">حذف ×</button>'+(p.image_url?'<img src="'+escapeHtml(p.image_url)+'" alt="'+escapeHtml(p.title)+'">':'<div class="compare-placeholder">ELNAZ</div>')+'<h3>'+escapeHtml(p.title)+'</h3><strong>'+money(p.price_toman)+'</strong><p>شناسه: '+escapeHtml(p.sku)+'</p><p>دسته: '+({women:"زنانه",men:"مردانه",kids:"لباس زیر",underwear:"لباس زیر",hair_accessories:"اکسسوری مو"}[p.category]||"—")+'</p><p>موجودی: '+faNumber(p.stock_quantity)+'</p><p>سایزها: '+escapeHtml((p.variants?.sizes||[]).join("، ")||"ثبت نشده")+'</p><p>رنگ‌ها: '+escapeHtml((p.variants?.colors||[]).join("، ")||"ثبت نشده")+'</p></article>').join("")+'</div>';
  target.querySelectorAll("[data-remove-compare]").forEach(b=>b.addEventListener("click",()=>{state.compare=state.compare.filter(id=>id!==Number(b.dataset.removeCompare));saveCompare();renderCompare()}));
}


$("trackOrderOpen").addEventListener("click",()=>{$("trackingResult").textContent="";$("trackingDialog").showModal()});
$("trackingClose").addEventListener("click",()=>$("trackingDialog").close());
$("trackingForm").addEventListener("submit",async e=>{
  e.preventDefault();
  const button=$("trackSubmit"),resultBox=$("trackingResult");
  button.disabled=true;button.textContent="در حال بررسی...";
  resultBox.textContent="";
  const form=new FormData(e.currentTarget);
  try{
    const response=await fetch("/api/v1/orders/track",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(form.entries()))});
    const result=await response.json();
    if(!response.ok)throw new Error(result.error||"پیگیری سفارش انجام نشد.");
    const created=new Date(result.created_at);
    const date=Number.isNaN(created.getTime())?"—":created.toLocaleString("fa-IR",{dateStyle:"medium",timeStyle:"short"});
    const shipped=result.shipped_at?new Date(result.shipped_at):null;
    const shippedDate=shipped&&!Number.isNaN(shipped.getTime())?shipped.toLocaleString("fa-IR",{dateStyle:"medium",timeStyle:"short"}):"—";
    const trackingLink=/^https?:\/\//i.test(result.tracking_url||"")?'<a class="tracking-external-link" href="'+escapeHtml(result.tracking_url)+'" target="_blank" rel="noopener noreferrer">پیگیری در سامانه شرکت پستی ↗</a>':"";
    const shipment=result.tracking_code?'<div class="tracking-shipment"><span>شرکت حمل</span><strong>'+escapeHtml(result.shipping_provider||"—")+'</strong><span>کد رهگیری مرسوله</span><strong dir="ltr">'+escapeHtml(result.tracking_code)+'</strong><span>تاریخ ارسال</span><strong>'+escapeHtml(shippedDate)+'</strong>'+(result.delivery_note?'<span>توضیحات ارسال</span><strong>'+escapeHtml(result.delivery_note)+'</strong>':"")+trackingLink+'</div>':'<p class="tracking-pending">اطلاعات کد رهگیری هنوز ثبت نشده است. پس از تحویل مرسوله به شرکت پستی، این بخش به‌روزرسانی می‌شود.</p>';
    const notifications=Array.isArray(result.notifications)?result.notifications:[];
    const notificationHtml=notifications.length?'<section class="order-notifications"><div class="order-notifications-head"><b>اعلان‌ها و تاریخچه سفارش</b><span>'+faNumber(notifications.length)+' رویداد</span></div><ol>'+notifications.map(item=>{const eventDate=new Date(item.created_at);const eventTime=Number.isNaN(eventDate.getTime())?"—":eventDate.toLocaleString("fa-IR",{dateStyle:"medium",timeStyle:"short"});return '<li class="order-notification"><span class="notification-dot"></span><div><strong>'+escapeHtml(item.title)+'</strong><p>'+escapeHtml(item.message||"")+'</p><time>'+escapeHtml(eventTime)+'</time></div></li>'}).join("")+'</ol><p class="notification-hint">برای مشاهده آخرین تغییرات، وضعیت سفارش را دوباره بررسی کنید.</p></section>':'';
    resultBox.innerHTML='<div class="tracking-card"><span>کد سفارش</span><strong>'+escapeHtml(result.order_number)+'</strong><span>وضعیت فعلی</span><strong>'+escapeHtml(result.status_label)+'</strong><span>زمان ثبت</span><strong>'+escapeHtml(date)+'</strong><span>مبلغ سفارش</span><strong>'+money(result.total_toman)+'</strong><span>امتیاز باشگاه مشتریان</span><strong>'+faNumber(result.loyalty_points||0)+' امتیاز</strong></div>'+shipment+notificationHtml;
  }catch(error){resultBox.textContent=error.message||"خطا در ارتباط با سرور."}
  finally{button.disabled=false;button.textContent="بررسی وضعیت سفارش"}
});

$("checkoutButton").addEventListener("click",()=>{closeCart();renderCheckoutReview();$("checkoutDialog").showModal()});
$("checkoutClose").addEventListener("click",()=>$("checkoutDialog").close());
$("checkoutForm").addEventListener("submit",async e=>{
  e.preventDefault();const checkoutForm=e.currentTarget;
  if(!state.cart.length){$("checkoutMessage").textContent="سبد خرید خالی است؛ ابتدا محصولی انتخاب کنید.";return}
  const button=$("submitOrder"),message=$("checkoutMessage");button.disabled=true;button.textContent="در حال ثبت...";message.replaceChildren();
  const form=new FormData(checkoutForm),payload=Object.fromEntries(form.entries());payload.items=state.cart.map(x=>({product_id:x.product_id,quantity:x.quantity,size:x.size||"",color:x.color||""}));payload.coupon_code=String(payload.coupon_code||"").trim().toUpperCase();
  try{
    message.textContent="در حال بررسی قیمت و موجودی لحظه‌ای کالاها...";
    const latest=await Promise.all([...new Set(state.cart.map(x=>x.product_id))].map(async id=>{
      const response=await fetch("/api/v1/products/"+id);
      if(!response.ok)throw new Error("یکی از محصولات دیگر در دسترس نیست؛ سبد خرید را بررسی کنید.");
      return response.json();
    }));
    const byId=new Map(latest.map(product=>[product.id,product]));
    let priceChanged=false;
    for(const item of state.cart){
      const product=byId.get(item.product_id);
      if(!product||product.stock_quantity<item.quantity){
        item._current_stock=product?.stock_quantity??0;
        saveCart();
        throw new Error("موجودی «"+(product?.title||item.title)+"» کافی نیست. تعداد را اصلاح کنید یا کالا را حذف کنید.");
      }
      item._current_stock=product.stock_quantity;
      if(Number(item.price_toman)!==Number(product.price_toman)){
        item.price_toman=product.price_toman;item.title=product.title;item.image_url=product.image_url||"";
        priceChanged=true;
      }
    }
    saveCart();
    if(priceChanged)throw new Error("قیمت بعضی کالاها به‌روز شد. مبلغ جدید را بررسی کنید و دوباره سفارش را ثبت کنید.");
    const response=await fetch("/api/v1/orders",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const result=await response.json();if(!response.ok)throw new Error(result.error||"ثبت سفارش انجام نشد.");
    const success=document.createElement("section");success.className="order-success";
    const mark=document.createElement("span");mark.className="order-success-mark";mark.textContent="✓";
    const title=document.createElement("h3");title.textContent="درخواست سفارش ثبت شد";
    const detail=document.createElement("p");detail.textContent=(result.message||"درخواست خرید شما ثبت شد.")+" کد سفارش: "+result.order_number;
    const total=document.createElement("strong");total.textContent="مبلغ نهایی ثبت‌شده: "+money(result.total_toman);
    const track=document.createElement("button");track.type="button";track.className="text-button order-track-shortcut";track.textContent="پیگیری همین سفارش ←";
    track.addEventListener("click",()=>{$("trackingForm").elements.order_number.value=result.order_number;$("trackingForm").elements.phone.value=payload.phone;$("trackingResult").textContent="";$("checkoutDialog").close();$("trackingDialog").showModal()});
    success.append(mark,title,detail,total,track);message.replaceChildren(success);
    state.cart=[];saveCart();checkoutForm.reset();
  }catch(err){message.textContent=err.message||"خطا در ارتباط با سرور."}
  finally{button.disabled=false;button.textContent="ثبت درخواست سفارش"}
});
$("year").textContent=new Date().getFullYear();renderCart();renderFavoriteCount();renderCompareCount();loadProducts();if(new URLSearchParams(location.search).get("cart")==="1"){openCart();history.replaceState(null,"",location.pathname)}

// Keep cart and saved lists consistent when the same storefront is open in another tab.
window.addEventListener("storage",event=>{
  if(event.key==="elnaz-cart"){state.cart=loadCart();renderCart()}
  if(event.key==="elnaz-favorites"){state.favorites=loadFavorites();if(state.favoritesOnly){state.page=1;state.products=[];loadProducts()}else renderProducts();renderFavoriteCount()}
  if(event.key==="elnaz-compare"){state.compare=loadCompare();renderCompareCount();renderProducts()}
});
