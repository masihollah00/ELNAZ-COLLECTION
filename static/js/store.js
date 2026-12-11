const state = {category:"all", search:"", sort:"newest", page:1, pages:1, products:[], cart:loadCart()};
const $ = (id) => document.getElementById(id);
const faNumber = (value) => Number(value || 0).toLocaleString("fa-IR");
const money = (value) => faNumber(value) + " تومان";
function loadCart(){try{return JSON.parse(localStorage.getItem("elnaz-cart")||"[]")}catch{return []}}
function saveCart(){localStorage.setItem("elnaz-cart",JSON.stringify(state.cart));renderCart()}
function escapeHtml(value){return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
async function loadProducts(append=false){
  const grid=$("productGrid");
  if(!append) grid.innerHTML='<div class="catalog-empty"><span class="empty-mark">EC</span><h3>در حال دریافت مجموعه...</h3></div>';
  const params=new URLSearchParams({page:String(state.page),per_page:"24",sort:state.sort});
  if(state.category!=="all")params.set("category",state.category);
  if(state.search)params.set("q",state.search);
  try{
    const response=await fetch("/api/v1/products?"+params.toString());
    if(!response.ok)throw new Error("catalog");
    const data=await response.json();state.pages=data.pages;state.products=append?state.products.concat(data.items):data.items;
    renderProducts();$("resultCount").textContent=faNumber(data.total)+" محصول";
    $("loadMore").hidden=state.page>=state.pages;
  }catch{
    grid.innerHTML='<div class="catalog-empty"><span class="empty-mark">EC</span><h3>ارتباط با فروشگاه برقرار نشد</h3><p>لطفاً اتصال اینترنت را بررسی و دوباره تلاش کنید.</p><button class="text-button" onclick="loadProducts()">تلاش دوباره ←</button></div>';
  }
}
function renderProducts(){
  const grid=$("productGrid");
  if(!state.products.length){grid.innerHTML='<div class="catalog-empty"><span class="empty-mark">EC</span><h3>هنوز محصولی در این دسته ثبت نشده است</h3><p>پس از تأیید و ثبت کالاها، مجموعه در همین‌جا نمایش داده می‌شود.</p></div>';return}
  grid.innerHTML=state.products.map(p=>'<article class="product-card"><div class="product-image">'+(p.image_url?'<img loading="lazy" src="'+escapeHtml(p.image_url)+'" alt="'+escapeHtml(p.title)+'">':'<span class="product-placeholder">ELNAZ</span>')+'</div><div class="product-info"><h3>'+escapeHtml(p.title)+'</h3><div class="product-meta"><span>'+({women:"زنانه",men:"مردانه",kids:"بچگانه"}[p.category]||"مجموعه")+'</span><span class="product-price">'+money(p.price_toman)+'</span></div><button class="text-button add-to-cart" data-id="'+p.id+'">افزودن به سبد +</button></div></article>').join("");
  grid.querySelectorAll(".add-to-cart").forEach(button=>button.addEventListener("click",()=>addToCart(Number(button.dataset.id))));
}
function addToCart(id){
  const product=state.products.find(p=>p.id===id);if(!product)return;
  const row=state.cart.find(x=>x.product_id===id);
  if(row){if(row.quantity<20)row.quantity++}else state.cart.push({product_id:id,title:product.title,price_toman:product.price_toman,quantity:1});
  saveCart();openCart();
}
function renderCart(){
  const count=state.cart.reduce((n,x)=>n+x.quantity,0),total=state.cart.reduce((n,x)=>n+x.price_toman*x.quantity,0);
  $("cartCount").textContent=faNumber(count);$("cartTotal").textContent=money(total);$("checkoutButton").disabled=!count;
  $("cartItems").innerHTML=state.cart.length?state.cart.map(x=>'<div class="cart-row"><div><h4>'+escapeHtml(x.title)+'</h4><p>'+money(x.price_toman)+'</p><div class="quantity-control"><button data-action="minus" data-id="'+x.product_id+'">−</button><span>'+faNumber(x.quantity)+'</span><button data-action="plus" data-id="'+x.product_id+'">+</button></div></div><button class="remove-item" data-action="remove" data-id="'+x.product_id+'">حذف</button></div>').join(""):'<p class="cart-empty">سبد خریدت هنوز خالی است.</p>';
  $("cartItems").querySelectorAll("[data-action]").forEach(b=>b.addEventListener("click",()=>changeQuantity(Number(b.dataset.id),b.dataset.action)));
}
function changeQuantity(id,action){
  const item=state.cart.find(x=>x.product_id===id);if(!item)return;
  if(action==="remove"||action==="minus"&&item.quantity===1)state.cart=state.cart.filter(x=>x.product_id!==id);
  else if(action==="plus"&&item.quantity<20)item.quantity++;else if(action==="minus")item.quantity--;
  saveCart();
}
function openCart(){$("cartDrawer").classList.add("open");$("drawerBackdrop").classList.add("open");$("cartDrawer").setAttribute("aria-hidden","false")}
function closeCart(){$("cartDrawer").classList.remove("open");$("drawerBackdrop").classList.remove("open");$("cartDrawer").setAttribute("aria-hidden","true")}
function chooseCategory(category){state.category=category;state.page=1;state.products=[];document.querySelectorAll(".category-tab").forEach(b=>b.classList.toggle("active",b.dataset.category===category));loadProducts()}
let searchTimer;
$("searchInput").addEventListener("input",e=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{state.search=e.target.value.trim();state.page=1;state.products=[];loadProducts()},300)});
$("sortSelect").addEventListener("change",e=>{state.sort=e.target.value;state.page=1;state.products=[];loadProducts()});
document.querySelectorAll(".category-tab").forEach(b=>b.addEventListener("click",()=>chooseCategory(b.dataset.category)));
document.querySelectorAll(".main-nav [data-category]").forEach(a=>a.addEventListener("click",()=>chooseCategory(a.dataset.category)));
$("loadMore").addEventListener("click",()=>{state.page++;loadProducts(true)});
$("cartToggle").addEventListener("click",openCart);$("cartClose").addEventListener("click",closeCart);$("drawerBackdrop").addEventListener("click",closeCart);
$("mobileMenu").addEventListener("click",()=>$("mainNav").classList.toggle("open"));
$("searchToggle").addEventListener("click",()=>{$("searchInput").focus();$("shop").scrollIntoView({behavior:"smooth"})});
$("checkoutButton").addEventListener("click",()=>{closeCart();$("checkoutDialog").showModal()});
$("checkoutClose").addEventListener("click",()=>$("checkoutDialog").close());
$("checkoutForm").addEventListener("submit",async e=>{
  e.preventDefault();const button=$("submitOrder"),message=$("checkoutMessage");button.disabled=true;button.textContent="در حال ثبت...";
  const form=new FormData(e.currentTarget),payload=Object.fromEntries(form.entries());payload.items=state.cart.map(x=>({product_id:x.product_id,quantity:x.quantity}));
  try{const response=await fetch("/api/v1/orders",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});const result=await response.json();if(!response.ok)throw new Error(result.error||"ثبت سفارش انجام نشد.");
    message.textContent=result.message+" کد پیگیری: "+result.order_number;state.cart=[];saveCart();e.currentTarget.reset();
  }catch(err){message.textContent=err.message||"خطا در ارتباط با سرور."}
  finally{button.disabled=false;button.textContent="ثبت درخواست سفارش"}
});
$("newsletterForm").addEventListener("submit",e=>{e.preventDefault();$("newsletterMessage").textContent="سرویس خبرنامه هنوز متصل نشده است؛ در این مرحله اطلاعات شما ذخیره نمی‌شود."});
$("year").textContent=new Date().getFullYear();renderCart();loadProducts();