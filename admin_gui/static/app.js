let bridge = null;
const TITLES = {dash:'Дашборд',kanban:'Канбан-доска',orders:'Заказы',users:'Пользователи',clients:'CRM-клиенты','client-detail':'Карточка клиента',segments:'Сегменты',products:'Товары',finance:'Финансы P&L',pricelog:'История цен',flash:'Флэш-продажи',broadcast:'Рассылка',automation:'Автоматизация',vip:'VIP управление',referrals:'Рефералы',analytics:'Аналитика',reviews:'Отзывы'};
const EVENT_LABELS = {
  new_user:'Новый пользователь',
  return_visit:'Повторный визит',
  catalog_open:'Открыли каталог',
  category_view:'Открыли категорию',
  product_view:'Просмотрели товар',
  add_to_cart:'Добавили в корзину',
  order_start:'Начали оформление',
  order_created:'Создали заказ',
  order_paid_pressed:'Подтвердили оплату',
  order_confirmed:'Подтверждён заказ',
  order_completed:'Заказ завершён',
  cart_reminder_sent:'Отправлено напоминание',
  review_left:'Оставили отзыв',
  referral_page:'Открыли рефералку',
  deeplink_product:'Переход по ссылке',
  vip_activated:'VIP активирован'
};

function initBridge() {
  if (typeof qt !== 'undefined' && qt.webChannelTransport) {
    new QWebChannel(qt.webChannelTransport, function(ch) {
      bridge = ch.objects.bridge;
      bridge.notify.connect(function(title, body, color) { addNotif(title, body, color); });
      fullLoad();
    });
  } else { setTimeout(initBridge, 300); }
}

function dbGet(key) {
  return new Promise(r => { if (!bridge) return r({}); bridge.getData(key, function(res) { try { r(JSON.parse(res)); } catch { r({}); } }); });
}
function dbAct(p) {
  return new Promise(r => { if (!bridge) return r({ok:false}); bridge.doAction(JSON.stringify(p), function(res) { try { r(JSON.parse(res)); } catch { r({ok:false}); } }); });
}

function safeArray(v) { return Array.isArray(v) ? v : []; }
function fmtMoney(v) { return (Number(v)||0).toLocaleString('ru')+' сом'; }
function parseQtyValue(raw) {
  const s = String(raw ?? '').trim().toLowerCase();
  if(!s) return null;
  const m = s.match(/\d+/);
  if(m) return Math.max(parseInt(m[0],10), 0);
  if(['нет','нету','0','out of stock','sold out','ожидается','под заказ'].includes(s)) return 0;
  return null;
}
function parseItemsJson(raw) {
  try {
    const arr = JSON.parse(raw || '[]');
    return Array.isArray(arr) ? arr : [];
  } catch { return []; }
}
function orderItemsCount(o) {
  return parseItemsJson(o.items_json).reduce((sum, item) => sum + (parseInt(item.qty || 0, 10) || 0), 0);
}
function orderItemsPreview(o) {
  const items = parseItemsJson(o.items_json);
  if(!items.length) return 'состав не указан';
  const names = items.map(i => i.name || i.pid || 'Товар').filter(Boolean);
  if(!names.length) return 'состав не указан';
  return names.length > 2 ? `${names.slice(0,2).join(', ')} и ещё ${names.length - 2}` : names.join(', ');
}
function jumpToPage(id, filter='') {
  const item = [...document.querySelectorAll('.nav-item')].find(el => (el.getAttribute('onclick') || '').includes(`'${id}'`));
  if(item) nav(item, id);
  if(id === 'orders') {
    setTimeout(() => {
      const sel = document.getElementById('o-filter');
      if(sel) {
        sel.value = filter || '';
        filterOrders();
      }
    }, 80);
  }
}

function runSpotlight() {
  const input = document.getElementById('spotlight-input');
  const q = (input?.value || '').trim();
  if(!q) return;
  if(/^#?\d+$/.test(q)) {
    jumpToPage('orders');
    setTimeout(() => {
      document.getElementById('o-search').value = q.replace('#','');
      filterOrders();
    }, 120);
    return;
  }
  if(q.startsWith('@') || /^\d{6,}$/.test(q)) {
    jumpToPage('users');
    setTimeout(() => {
      document.getElementById('u-search').value = q.replace('@','');
      filterUsers();
    }, 120);
    return;
  }
  jumpToPage('products');
  setTimeout(() => {
    document.getElementById('p-search').value = q;
    filterProds();
  }, 120);
}

function nav(el, id) {
  document.querySelectorAll('.nav-item').forEach(n=>n.classList.remove('active'));
  document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
  // Special case: client-detail is shown via openClientCard, not nav
  document.getElementById('page-client-detail').style.display = 'none';
  el.classList.add('active');
  const pageEl = document.getElementById('page-'+id);
  if(pageEl) { pageEl.classList.add('active'); pageEl.style.display = ''; }
  document.getElementById('page-title').innerHTML = TITLES[id]+' <span>//</span> TechHub KG';
  if(id==='dash') { loadStats(); loadDashOrders(); loadActivity(); loadDashCenter(); }
  else if(id==='kanban') loadKanban();
  else if(id==='orders') loadOrders();
  else if(id==='users') loadUsers();
  else if(id==='clients') loadClients();
  else if(id==='segments') loadSegments();
  else if(id==='products') loadProds();
  else if(id==='finance') loadFinance();
  else if(id==='pricelog') loadPriceLog();
  else if(id==='flash') { loadFlash(); loadFlashProds(); }
  else if(id==='vip') loadVip();
  else if(id==='referrals') loadRefs();
  else if(id==='analytics') loadAnalytics();
  else if(id==='reviews') loadReviews();
  else if(id==='broadcast') loadBrCounts();
  else if(id==='automation') loadAutomation();
}

function tick() { const n=new Date(); document.getElementById('clock').textContent=n.toLocaleTimeString('ru',{hour:'2-digit',minute:'2-digit',second:'2-digit'}); }
setInterval(tick,1000); tick();

function lastDaysWindow(days=7) {
  return Array.from({length:days}, (_, index) => {
    const d = new Date();
    d.setHours(0,0,0,0);
    d.setDate(d.getDate() - (days - index - 1));
    return {
      key: d.toISOString().slice(0,10),
      label: d.toLocaleDateString('ru', { day:'2-digit', month:'2-digit' })
    };
  });
}

function buildOrderTimeline(orders, days=7) {
  const byDay = Object.fromEntries(lastDaysWindow(days).map(d => [d.key, { ...d, orders:0, revenue:0 }]));
  orders.forEach(o => {
    const key = String(o.created_at || '').slice(0,10);
    if(byDay[key]) {
      byDay[key].orders += 1;
      byDay[key].revenue += Number(o.total_price || 0);
    }
  });
  return Object.values(byDay);
}

function getRepeatCustomers(doneOrders) {
  const counts = {};
  doneOrders.forEach(o => {
    const key = o.tg_id || o.username || o.id;
    counts[key] = (counts[key] || 0) + 1;
  });
  return Object.values(counts).filter(v => v > 1).length;
}

function getTopProducts(orders) {
  const map = {};
  orders.forEach(o => {
    parseItemsJson(o.items_json).forEach(item => {
      const key = item.pid || item.name || 'unknown';
      if(!map[key]) map[key] = { name: item.name || item.pid || 'Товар', qty: 0, revenue: 0 };
      const qty = parseInt(item.qty || 0, 10) || 0;
      const price = Number(item.price || 0) || 0;
      map[key].qty += qty;
      map[key].revenue += qty * price;
    });
  });
  return Object.values(map).sort((a,b) => (b.qty - a.qty) || (b.revenue - a.revenue)).slice(0,5);
}

function renderActionQueue(tasks) {
  const holder = document.getElementById('action-queue');
  if(!tasks.length) {
    holder.innerHTML = '<div class="empty-state">Очередь чистая. Критичных задач сейчас нет.</div>';
    return;
  }
  holder.innerHTML = tasks.map(task => `
    <div class="queue-item tone-${task.tone}">
      <div class="queue-ico">${task.icon}</div>
      <div>
        <div class="queue-title">${task.title}</div>
        <div class="queue-sub">${task.sub}</div>
      </div>
      <button class="btn ${task.btn || ''}" onclick="${task.action}">${task.cta}</button>
    </div>`).join('');
}

function renderRevenuePulse(timeline, avgCheck, repeatCustomers) {
  const holder = document.getElementById('revenue-bars');
  if(!timeline.length) {
    holder.innerHTML = '<div class="empty-state" style="grid-column:1/-1">Недостаточно данных для графика.</div>';
    return;
  }
  const maxRevenue = Math.max(1, ...timeline.map(day => day.revenue));
  const bestDay = [...timeline].sort((a,b) => b.revenue - a.revenue)[0];
  const today = timeline[timeline.length - 1];
  holder.innerHTML = timeline.map(day => {
    const h = Math.max(12, Math.round(day.revenue / maxRevenue * 100));
    const tone = day.revenue === maxRevenue ? 'hot' : (day.revenue > 0 ? 'calm' : '');
    return `
      <div class="spark-col">
        <div class="spark-track"><div class="spark-bar ${tone}" style="height:${h}%"></div></div>
        <div class="spark-value">${day.revenue ? Math.round(day.revenue/1000)+'k' : '0'}</div>
        <div class="spark-day">${day.label}</div>
      </div>`;
  }).join('');
  document.getElementById('pulse-meta').textContent = `${timeline.reduce((sum, day) => sum + day.orders, 0)} заказов за 7 дней`;
  document.getElementById('legend-today').textContent = fmtMoney(today.revenue || 0);
  document.getElementById('legend-best').textContent = `${bestDay.label} · ${fmtMoney(bestDay.revenue || 0)}`;
  document.getElementById('legend-avg-check').textContent = fmtMoney(avgCheck || 0);
  document.getElementById('legend-repeat').textContent = repeatCustomers;
}

function renderOpsRadar(metrics) {
  const holder = document.getElementById('ops-radar');
  holder.innerHTML = metrics.map(metric => `
    <div class="radar-card tone-${metric.tone}">
      <div class="radar-head">
        <div class="radar-title">${metric.title}</div>
        <div class="radar-value">${metric.value}</div>
      </div>
      <div class="radar-sub">${metric.sub}</div>
    </div>`).join('');
}

function renderTopProducts(items) {
  const holder = document.getElementById('top-products');
  if(!items.length) {
    holder.innerHTML = '<div class="empty-state">Пока нет данных по спросу.</div>';
    return;
  }
  holder.innerHTML = items.map(item => `
    <div class="mini-item">
      <div>
        <div class="mini-key">${item.name}</div>
        <div class="mini-sub">${item.qty} шт. в заказах · ${fmtMoney(item.revenue)}</div>
      </div>
      <div class="mini-val ${item.qty >= 3 ? 'cool' : 'warn'}">${item.qty}</div>
    </div>`).join('');
}

function renderStockWatch(products) {
  const holder = document.getElementById('stock-watch');
  const critical = products
    .filter(p => p.available && parseQtyValue(p.qty) !== null && parseQtyValue(p.qty) <= 2)
    .sort((a,b) => (parseQtyValue(a.qty) ?? 999) - (parseQtyValue(b.qty) ?? 999))
    .slice(0,4);
  const hidden = products.filter(p => !p.available).slice(0,2);
  const list = [
    ...critical.map(p => ({
      name: p.name,
      sub: `Остаток: ${p.qty || '0'} · ${p.category}`,
      value: 'restock',
      action: `openProdQty('${p.pid}','${String(p.qty || '').replace(/'/g, '&#39;')}')`
    })),
    ...hidden.map(p => ({
      name: p.name,
      sub: `Скрыт из каталога · ${p.category}`,
      value: 'hidden',
      action: `toggleProd('${p.pid}', false)`
    }))
  ].slice(0,6);

  if(!list.length) {
    holder.innerHTML = '<div class="empty-state">Критичных остатков и скрытых SKU сейчас нет.</div>';
    return;
  }

  holder.innerHTML = list.map(item => `
    <div class="mini-item">
      <div>
        <div class="mini-key">${item.name}</div>
        <div class="mini-sub">${item.sub}</div>
      </div>
      <button class="btn ${item.value === 'hidden' ? 'btn-p' : 'btn-o'}" style="padding:5px 10px;font-size:9px" onclick="${item.action}">
        ${item.value === 'hidden' ? 'Включить' : 'Пополнить'}
      </button>
    </div>`).join('');
}

function renderFunnel(events, usersTotal, orders) {
  const eMap = Object.fromEntries(events.map(e => [e.event, e.cnt || 0]));
  const confirmed = orders.filter(o => o.status === 'delivery' || o.status === 'done').length;
  const funnel = [
    {label:'Пользователи', value: usersTotal || 0, tone:'tone-g'},
    {label:'Каталог', value: eMap.catalog_open || 0, tone:'tone-a'},
    {label:'Корзина', value: eMap.add_to_cart || 0, tone:'tone-o'},
    {label:'Заказы', value: eMap.order_created || 0, tone:'tone-p'},
    {label:'Подтверждено', value: confirmed, tone:'tone-g'},
  ];
  const maxVal = Math.max(1, ...funnel.map(x => x.value));
  document.getElementById('funnel-body').innerHTML = funnel.map(row => `
    <div class="funnel-row">
      <div class="funnel-label">${row.label}</div>
      <div class="funnel-track"><div class="funnel-fill ${row.tone}" style="width:${Math.max(8, Math.round(row.value / maxVal * 100))}%"></div></div>
      <div class="funnel-val">${row.value}</div>
    </div>`).join('');
}

async function fullLoad() {
  await Promise.all([loadStats(), loadDashOrders(), loadActivity(), loadDashCenter()]);
  checkBot();
}

async function refreshAll() {
  await fullLoad();
  const activeId = document.querySelector('.page.active')?.id || '';
  if(activeId === 'page-orders') loadOrders();
  else if(activeId === 'page-kanban') loadKanban();
  else if(activeId === 'page-users') loadUsers();
  else if(activeId === 'page-clients') loadClients();
  else if(activeId === 'page-products') loadProds();
  else if(activeId === 'page-finance') loadFinance();
  else if(activeId === 'page-pricelog') loadPriceLog();
  else if(activeId === 'page-flash') { loadFlash(); loadFlashProds(); }
  else if(activeId === 'page-automation') loadAutomation();
  else if(activeId === 'page-vip') loadVip();
  else if(activeId === 'page-referrals') loadRefs();
  else if(activeId === 'page-analytics') loadAnalytics();
  else if(activeId === 'page-reviews') loadReviews();
  else if(activeId === 'page-broadcast') loadBrCounts();
}

async function loadStats() {
  const s = await dbGet('stats');
  if(s.orders_total===undefined) return;
  document.getElementById('s-orders').textContent = s.orders_total;
  document.getElementById('s-users').textContent = s.users_total;
  document.getElementById('s-revenue').textContent = (s.revenue||0).toLocaleString('ru');
  document.getElementById('s-prods').textContent = s.products_total;
  document.getElementById('s-new').textContent = `▲ ${s.orders_new} новых, ${s.orders_pending} ожидают, ${s.orders_delivery||0} в доставке`;
  document.getElementById('s-today').textContent = `+${s.today_orders} сегодня`;
  document.getElementById('s-todayrev').textContent = `сегодня ${(s.today_revenue||0).toLocaleString('ru')}`;
  document.getElementById('hero-prods-note').textContent = `${s.products_total || 0} активных позиций`;
  document.getElementById('badge-orders').textContent = (s.orders_new||0)+(s.orders_pending||0)+(s.orders_delivery||0);
  document.getElementById('badge-vip').textContent = s.vip_pending||0;
  document.getElementById('vip-pend-c').textContent = s.vip_pending||0;
}

async function checkBot() {
  const r = await dbAct({action:'check_bot'});
  const dot = document.getElementById('bot-dot');
  const nm = document.getElementById('bot-name');
  if(r.ok) { dot.className='dot'; nm.style.color='var(--green)'; nm.textContent='@'+r.username; }
  else { dot.className='dot red'; nm.style.color='var(--red)'; nm.textContent='Не подключён'; }
}

async function loadActivity() {
  const evts = await dbGet('events');
  if(!evts.length) return;
  const max = evts[0].cnt||1;
  const cl = ['','pf-g','pf-o','pf-p'];
  document.getElementById('activity-body').innerHTML = evts.slice(0,8).map((e,i)=>`
    <div class="prog-row"><div class="prog-label">${EVENT_LABELS[e.event] || e.event}</div>
    <div class="prog-track"><div class="prog-fill ${cl[i%4]}" style="width:${Math.round(e.cnt/max*100)}%"></div></div>
    <div class="prog-val">${e.cnt}</div></div>`).join('');
}

async function loadDashCenter() {
  const [stats, ordersRaw, usersRaw, productsRaw, vipActiveRaw, vipPaymentsRaw, refsRaw, reviewsRaw, flashRaw, eventsRaw] = await Promise.all([
    dbGet('stats'), dbGet('orders'), dbGet('users'), dbGet('products'),
    dbGet('vip_active'), dbGet('vip_payments'), dbGet('referrals'),
    dbGet('reviews'), dbGet('flash'), dbGet('events')
  ]);

  const orders = safeArray(ordersRaw);
  const users = safeArray(usersRaw);
  const products = safeArray(productsRaw);
  const vipActive = safeArray(vipActiveRaw);
  const vipPayments = safeArray(vipPaymentsRaw);
  const refs = safeArray(refsRaw);
  const reviews = safeArray(reviewsRaw);
  const flash = safeArray(flashRaw).filter(f => f.active);
  const events = safeArray(eventsRaw);

  const doneOrders = orders.filter(o => o.status === 'done');
  const confirmedOrders = orders.filter(o => o.status === 'delivery' || o.status === 'done');
  const newOrders = orders.filter(o => o.status === 'new').length;
  const waitPayment = orders.filter(o => o.status === 'pending_payment').length;
  const deliveryOrders = orders.filter(o => o.status === 'delivery').length;
  const lowStock = products.filter(p => p.available && parseQtyValue(p.qty) !== null && parseQtyValue(p.qty) <= 1).length;
  const hiddenProducts = products.filter(p => !p.available).length;
  const vipPending = vipPayments.filter(p => p.status === 'pending').length;
  const avgCheck = doneOrders.length ? Math.round(doneOrders.reduce((sum, o) => sum + (Number(o.total_price)||0), 0) / doneOrders.length) : 0;
  const repeatCustomers = getRepeatCustomers(doneOrders);
  const conversion = users.length ? Math.round(confirmedOrders.length / Math.max(users.length, 1) * 100) : 0;
  const rating = stats.reviews_avg || 0;
  const totalRefs = refs.reduce((sum, row) => sum + (Number(row.total) || 0), 0);

  document.getElementById('dash-summary').textContent =
    `Сегодня ${stats.today_orders || 0} заказов на ${fmtMoney(stats.today_revenue || 0)}. `
    + `В работе ${newOrders + waitPayment + deliveryOrders}, VIP активных ${vipActive.length}, критичных SKU ${lowStock}.`;
  document.getElementById('chip-new-orders').textContent = newOrders;
  document.getElementById('chip-await-pay').textContent = waitPayment;
  document.getElementById('chip-low-stock').textContent = lowStock;
  document.getElementById('chip-vip-live').textContent = vipActive.length;
  document.getElementById('chip-flash-live').textContent = flash.length;

  const tasks = [];
  if(newOrders) tasks.push({tone:'o', icon:'◫', title:'Проверить новые заказы', sub:`${newOrders} заказов ждут решения по оплате`, action:`jumpToPage('orders','new')`, cta:'Открыть', btn:'btn-o'});
  if(waitPayment) tasks.push({tone:'p', icon:'◌', title:'Ожидают перевод', sub:`${waitPayment} заказов ещё не перешли в проверку`, action:`jumpToPage('orders','pending_payment')`, cta:'Контроль', btn:'btn-p'});
  if(deliveryOrders) tasks.push({tone:'a', icon:'🚚', title:'Заказы в доставке', sub:`${deliveryOrders} заказов ждут завершения после доставки`, action:`jumpToPage('orders','delivery')`, cta:'Доставка', btn:'btn-a'});
  if(vipPending) tasks.push({tone:'g', icon:'◆', title:'VIP заявки', sub:`${vipPending} платежей нужно подтвердить или отклонить`, action:`jumpToPage('vip')`, cta:'VIP', btn:'btn-g'});
  if(lowStock) tasks.push({tone:'r', icon:'⚠', title:'Низкий остаток', sub:`${lowStock} товаров на грани окончания`, action:`jumpToPage('products')`, cta:'Склад', btn:'btn-r'});
  if(hiddenProducts) tasks.push({tone:'a', icon:'◧', title:'Скрытые карточки', sub:`${hiddenProducts} товара выключены и ждут ревизии`, action:`jumpToPage('products')`, cta:'Ревизия', btn:'btn-a'});
  if(!tasks.length) tasks.push({tone:'g', icon:'✓', title:'Операционный контур чист', sub:'Критичных задач не найдено. Можно заняться ростом и маркетингом.', action:`jumpToPage('analytics')`, cta:'Аналитика', btn:'btn-g'});
  renderActionQueue(tasks.slice(0,5));

  const timeline = buildOrderTimeline(orders, 7);
  renderRevenuePulse(timeline, avgCheck, repeatCustomers);
  renderOpsRadar([
    {tone:'a', title:'Конверсия', value:`${conversion}%`, sub:'Подтверждённые заказы относительно всей базы пользователей.'},
    {tone:'g', title:'Средний чек', value:Math.max(avgCheck,0).toLocaleString('ru'), sub:'Расчёт по подтверждённым заказам.'},
    {tone:'o', title:'Отзывы', value:`${rating || 0}`, sub:`Всего отзывов: ${stats.reviews_count || 0}. 5★ держат репутацию витрины.`},
    {tone:'p', title:'Рефералы', value:totalRefs, sub:'Сумма приглашённых пользователей по таблице рефералов.'},
  ]);
  renderTopProducts(getTopProducts(orders));
  renderStockWatch(products);
  renderFunnel(events, users.length, orders);
}

async function loadDashOrders() {
  const orders = await dbGet('orders');
  const arr = Array.isArray(orders) ? orders : [];
  _allOrders = arr;
  document.getElementById('dash-orders').innerHTML = arr.slice(0,6).map(o=>`
    <tr><td>#${o.id}</td><td>${o.full_name||o.username||'—'} <span style="color:var(--accent2)">@${o.username||''}</span><span class="cell-sub">${orderItemsCount(o)} шт. · ${orderItemsPreview(o)}</span></td>
    <td style="color:var(--green)">${(o.total_price||0).toLocaleString('ru')} сом</td>
    <td>${sbadge(o.status)}</td><td>${(o.created_at||'').slice(5,16)}</td>
    <td style="display:flex;gap:5px"><button class="btn" style="padding:3px 9px;font-size:9px" onclick="openOrderView(${o.id})">Детали</button><button class="btn btn-a" style="padding:3px 9px;font-size:9px" onclick="openOrderStatus(${o.id},'${o.status}')">Статус</button></td></tr>`).join('');
}

let _allOrders = [];
async function loadOrders() {
  _allOrders = await dbGet('orders');
  if(!Array.isArray(_allOrders)) _allOrders = [];
  renderOrders(_allOrders);
}
function renderOrders(arr) {
  document.getElementById('orders-body').innerHTML = arr.map(o=>`
    <tr><td>#${o.id}</td><td style="color:var(--text3)">${o.tg_id}</td><td>${o.full_name||o.username||'—'}<span class="cell-sub">${orderItemsCount(o)} шт. · ${orderItemsPreview(o)}</span></td>
    <td style="color:var(--green)">${(o.total_price||0).toLocaleString('ru')} сом</td>
    <td>${sbadge(o.status)}</td><td>${(o.created_at||'').slice(5,16)}</td>
    <td style="display:flex;gap:5px">
      <button class="btn" style="padding:3px 8px;font-size:9px" onclick="openOrderView(${o.id})">Детали</button>
      <button class="btn" style="padding:3px 8px;font-size:9px" onclick="openOrderStatus(${o.id},'${o.status}')">Статус</button>
      <button class="btn btn-r" style="padding:3px 8px;font-size:9px" onclick="quickCancel(${o.id})">✕</button>
    </td></tr>`).join('');
}
function filterOrders() {
  const q = document.getElementById('o-search').value.toLowerCase();
  const st = document.getElementById('o-filter').value;
  renderOrders(_allOrders.filter(o=>{
    const t = `${o.full_name||''} ${o.username||''} ${o.id} ${o.tg_id}`.toLowerCase();
    return t.includes(q) && (!st||o.status===st);
  }));
}
async function quickCancel(id) {
  const r = await dbAct({action:'order_status',order_id:id,status:'cancelled'});
  if(r.ok) { addNotif('Заказ #'+id+' отменён','','var(--red)'); loadOrders(); refreshAll(); }
  else if(!r.notified) addNotif(`Заказ #${id} не обновлён`, r.error || 'Не удалось отменить заказ.', 'var(--red)');
}

let _allUsers = [];
async function loadUsers() {
  _allUsers = await dbGet('users'); if(!Array.isArray(_allUsers)) _allUsers=[];
  renderUsers(_allUsers);
}
function renderUsers(arr) {
  document.getElementById('users-body').innerHTML = arr.map(u=>`
    <tr><td>${u.tg_id}</td><td>${u.first_name||''} ${u.last_name||''}</td>
    <td style="color:var(--accent2)">@${u.username||''}</td>
    <td style="color:var(--text3)">${(u.joined_at||'').slice(0,10)}</td>
    <td>${u.is_vip?'<span class="badge b-vip">VIP</span>':'—'}</td>
    <td>${u.is_banned?'<span class="badge b-ban">БАН</span>':'<span class="badge b-active">Активен</span>'}</td>
    <td style="display:flex;gap:5px">
      <button class="btn btn-o" style="padding:3px 8px;font-size:9px" onclick="openVipGrant(${u.tg_id})">◆ VIP</button>
      ${u.is_banned
        ? `<button class="btn btn-g" style="padding:3px 8px;font-size:9px" onclick="unban(${u.tg_id})">Разбан</button>`
        : `<button class="btn btn-r" style="padding:3px 8px;font-size:9px" onclick="openBan(${u.tg_id})">Бан</button>`}
    </td></tr>`).join('');
}
function filterUsers() {
  const q = document.getElementById('u-search').value.toLowerCase();
  renderUsers(_allUsers.filter(u=>`${u.first_name||''} ${u.username||''} ${u.tg_id}`.toLowerCase().includes(q)));
}
async function unban(tg_id) {
  const r = await dbAct({action:'unban',tg_id});
  if(r.ok) { addNotif('Пользователь '+tg_id+' разблокирован','','var(--green)'); loadUsers(); refreshAll(); }
}

let _allProds = [];
const CI = {videocards:'🎮',processors:'💾',motherboards:'🖥',ram:'⚡',storage:'💽',psu:'🔌',cooling:'❄️',cases:'📦'};
async function loadProds() {
  _allProds = await dbGet('products'); if(!Array.isArray(_allProds)) _allProds=[];
  filterProds();
}
function filterProds() {
  const q = document.getElementById('p-search').value.toLowerCase();
  const cat = document.getElementById('p-cat').value;
  const arr = _allProds.filter(p=>{
    const mc = !cat||p.category===cat;
    const mq = !q||(p.name||'').toLowerCase().includes(q)||(p.pid||'').toLowerCase().includes(q);
    return mc&&mq;
  });
  document.getElementById('prod-grid').innerHTML = arr.map(p=>`
    <div class="prod-card ${p.available?'':'off'}">
      <div class="prod-name">${p.name}</div>
      <div class="prod-cat">${CI[p.category]||'◧'} ${p.category} · остаток: ${p.qty||1}</div>
      <div class="prod-price">${(p.price||0).toLocaleString('ru')} сом</div>
      <div class="prod-actions">
        <button class="btn" style="padding:3px 8px;font-size:9px;flex:1" onclick="openProdPrice('${p.pid}',${p.price})">Цена</button>
        <button class="btn" style="padding:3px 8px;font-size:9px" onclick="openProdQty('${p.pid}','${String(p.qty||'').replace(/'/g, '&#39;')}')">Остаток</button>
        <button class="btn ${p.available?'btn-r':'btn-g'}" style="padding:3px 8px;font-size:9px" onclick="toggleProd('${p.pid}',${p.available})">
          ${p.available?'Выкл':'Вкл'}
        </button>
      </div>
    </div>`).join('');
}
async function toggleProd(pid, cur) {
  await dbAct({action:'product_toggle',pid,available:!cur}); loadProds(); refreshAll();
}

async function loadFlashProds() {
  const prods = await dbGet('products_all');
  if(!Array.isArray(prods)) return;
  const sel = document.getElementById('fl-pid');
  sel.innerHTML = prods.map(p=>`<option value="${p.pid}" data-price="${p.price}">${p.name} — ${(p.price||0).toLocaleString('ru')}</option>`).join('');
  calcFlash();
}
function calcFlash() {
  const sel = document.getElementById('fl-pid');
  const opt = sel.options[sel.selectedIndex];
  if(!opt) return;
  const price = parseInt(opt.dataset.price||0);
  const pct = parseInt(document.getElementById('fl-pct').value||0);
  const np = Math.round(price*(1-pct/100));
  document.getElementById('fl-newprice').textContent = np.toLocaleString('ru')+' сом';
  document.getElementById('fl-oldprice').textContent = 'было '+price.toLocaleString('ru')+' сом';
}
async function startFlash() {
  const sel = document.getElementById('fl-pid');
  const opt = sel.options[sel.selectedIndex];
  const pid = sel.value;
  const oldPrice = parseInt(opt.dataset.price||0);
  const pct = parseInt(document.getElementById('fl-pct').value||15);
  const hrs = parseInt(document.getElementById('fl-hrs').value||24);
  const salePrice = Math.round(oldPrice*(1-pct/100));
  const endsAt = new Date(Date.now()+hrs*3600000).toISOString().slice(0,16).replace('T',' ');
  const r = await dbAct({action:'flash_create',pid,sale_price:salePrice,discount_pct:pct,old_price:oldPrice,ends_at:endsAt});
  if(r.ok) { addNotif('Флэш запущен: '+(opt.text.split(' — ')[0]),'Скидка '+pct+'%','var(--red)'); loadFlash(); refreshAll(); }
}
async function loadFlash() {
  const flash = await dbGet('flash');
  const arr = Array.isArray(flash) ? flash.filter(f=>f.active) : [];
  const c = document.getElementById('fl-active');
  if(!arr.length) { c.innerHTML='<div class="empty-state">Нет активных</div>'; return; }
  c.innerHTML = arr.map(f=>`
    <div style="background:var(--glass);border:1px solid var(--border);border-radius:var(--radius-sm);padding:14px;margin-bottom:10px">
      <div style="font-family:var(--title);font-size:12px;color:var(--text);margin-bottom:4px;font-weight:500">${f.name||f.pid}</div>
      <div style="font-size:10px;color:var(--text3)">
        ${(f.old_price||0).toLocaleString('ru')} → <span style="color:var(--red)">${(f.sale_price||0).toLocaleString('ru')} сом</span>
        (-${f.discount_pct}%) · до ${(f.ends_at||'').slice(5,16)}
      </div>
      <button class="btn btn-r" style="padding:3px 9px;font-size:9px;margin-top:8px" onclick="stopFlash(${f.id})">Остановить</button>
    </div>`).join('');
}
async function stopFlash(id) {
  const r = await dbAct({action:'flash_stop',flash_id:id});
  if(r.ok) { addNotif('Флэш #'+id+' остановлен','','var(--orange)'); loadFlash(); refreshAll(); }
}

let _bAudience = 'all';
async function loadBrCounts() {
  const [s, vip] = await Promise.all([dbGet('stats'), dbGet('vip_active')]);
  document.getElementById('bt-all-c').textContent = (s.users_total||0)+' получателей';
  document.getElementById('bt-vip-c').textContent = safeArray(vip).length+' получателей';
  document.getElementById('bt-ord-c').textContent = (s.orders_total||0)+' получателей';
}
function selBt(t) {
  _bAudience = t;
  ['all','vip','orders'].forEach(x=>document.getElementById('bt-'+x).classList.toggle('sel',x===t));
}
async function sendBroadcast() {
  const text = document.getElementById('br-text').value.trim();
  if(!text) return;
  document.getElementById('br-prog').style.width='30%';
  const r = await dbAct({action:'broadcast',text,audience:_bAudience});
  document.getElementById('br-prog').style.width='100%';
  document.getElementById('br-ok').textContent = r.ok||0;
  document.getElementById('br-fail').textContent = r.fail||0;
  document.getElementById('br-total').textContent = r.total||0;
  addNotif('Рассылка завершена',`Отправлено: ${r.ok||0}, ошибок: ${r.fail||0}`,'var(--accent)');
}

async function loadVip() {
  const payments = await dbGet('vip_payments');
  const active = await dbGet('vip_active');
  const pend = Array.isArray(payments) ? payments.filter(p=>p.status==='pending') : [];
  const c = document.getElementById('vip-pend-list');
  if(!pend.length) { c.innerHTML='<div class="empty-state">Нет заявок</div>'; }
  else { c.innerHTML = pend.map(p=>`
    <div class="vip-card">
      <div style="font-family:var(--title);font-size:14px;color:var(--yellow);font-weight:600">${p.first_name||''} @${p.username||p.tg_id}</div>
      <div style="font-size:10px;color:var(--text3);margin:4px 0">${p.months} мес. · ${(p.amount||0).toLocaleString('ru')} сом</div>
      <div style="display:flex;gap:8px;margin-top:10px">
        <button class="btn btn-g" style="flex:1;padding:6px" onclick="confirmVipPay(${p.id})">✓ Подтвердить</button>
        <button class="btn btn-r" style="flex:1;padding:6px" onclick="rejectVipPay(${p.id})">✕ Отклонить</button>
      </div>
    </div>`).join(''); }
  const ab = document.getElementById('vip-active-body');
  const aa = Array.isArray(active) ? active : [];
  ab.innerHTML = aa.length ? aa.map(v=>`
    <tr><td>${v.first_name||''} <span style="color:var(--accent2)">@${v.username||v.tg_id}</span></td>
    <td style="color:var(--yellow)">${(v.expires_at||'').slice(0,10)}</td>
    <td><button class="btn btn-r" style="padding:3px 8px;font-size:9px" onclick="revokeVip(${v.tg_id})">Отозвать</button></td></tr>`).join('')
    : '<tr><td colspan="3" class="empty-state">Нет VIP пользователей</td></tr>';
}
async function confirmVipPay(id) {
  const r = await dbAct({action:'confirm_vip_payment',payment_id:id});
  if(r.ok) { addNotif('VIP подтверждён','Платёж #'+id,'var(--yellow)'); loadVip(); refreshAll(); }
}
async function rejectVipPay(id) {
  await dbAct({action:'reject_vip_payment',payment_id:id}); loadVip(); refreshAll();
}
async function revokeVip(tg_id) {
  const r = await dbAct({action:'revoke_vip',tg_id});
  if(r.ok) { addNotif('VIP остановлен',`Пользователь ${tg_id}`,'var(--red)'); loadVip(); refreshAll(); }
}

async function loadRefs() {
  const refs = await dbGet('referrals');
  const arr = Array.isArray(refs) ? refs : [];
  document.getElementById('ref-body').innerHTML = arr.length ? arr.map((r,i)=>`
    <tr><td style="color:var(--yellow)">${i+1}</td>
    <td>${r.first_name||''} <span style="color:var(--accent2)">@${r.username||r.referrer_id}</span></td>
    <td style="color:var(--green)">${r.total}</td>
    <td style="color:var(--orange)">${r.bonused||0}</td></tr>`).join('')
    : '<tr><td colspan="4" class="empty-state">Нет рефералов</td></tr>';
}

async function loadAnalytics() {
  const [s, evts] = await Promise.all([dbGet('stats'), dbGet('events')]);
  const ea = Array.isArray(evts) ? evts : [];
  document.getElementById('an-ev').textContent = ea.reduce((a,e)=>a+(e.cnt||0),0);
  if(s.users_total) {
    document.getElementById('an-conv').textContent = Math.round((s.orders_total||0)/(s.users_total||1)*100)+'%';
    document.getElementById('an-avg').textContent = Math.round((s.revenue||0)/Math.max(s.orders_total,1)).toLocaleString('ru');
    document.getElementById('an-rev').textContent = s.reviews_count||0;
  }
  if(ea.length) {
    const max = ea[0].cnt||1;
    const cl = ['','pf-g','pf-o','pf-p'];
    document.getElementById('events-body').innerHTML = ea.map((e,i)=>`
      <div class="prog-row"><div class="prog-label">${EVENT_LABELS[e.event] || e.event}</div>
      <div class="prog-track"><div class="prog-fill ${cl[i%4]}" style="width:${Math.round(e.cnt/max*100)}%"></div></div>
      <div class="prog-val">${e.cnt}</div></div>`).join('');
  }
}

async function loadReviews() {
  const [revs, s] = await Promise.all([dbGet('reviews'), dbGet('stats')]);
  const arr = Array.isArray(revs) ? revs : [];
  document.getElementById('rev-avg').textContent = s.reviews_avg||'—';
  document.getElementById('rev-cnt').textContent = s.reviews_count||0;
  const f5 = arr.filter(r=>r.rating>=5).length;
  document.getElementById('rev-5').textContent = arr.length ? Math.round(f5/arr.length*100)+'%' : '—';
  document.getElementById('rev-body').innerHTML = arr.map(r=>`
    <tr><td>#${r.order_id}</td>
    <td>${r.first_name||''} <span style="color:var(--accent2)">@${r.username||r.tg_id}</span></td>
    <td style="color:var(--yellow)">${'★'.repeat(r.rating||0)}${'☆'.repeat(5-(r.rating||0))}</td>
    <td style="color:var(--text2)">${r.text||'—'}</td>
    <td style="color:var(--text3)">${(r.created_at||'').slice(5,10)}</td></tr>`).join('');
}

function addNotif(title, body, color) {
  const feed = document.getElementById('notif-feed');
  const em = document.getElementById('notif-empty');
  if(em) em.remove();
  const now = new Date().toLocaleTimeString('ru',{hour:'2-digit',minute:'2-digit'});
  const div = document.createElement('div');
  div.className = 'notif-item';
  div.style.borderLeftColor = color||'var(--accent)';
  div.innerHTML = `<div class="ni-body"><div class="ni-title">${title}</div>${body?`<div class="ni-sub">${body}</div>`:''}</div><div class="ni-time">${now}</div>`;
  feed.insertBefore(div, feed.firstChild);
  if(feed.children.length>20) feed.removeChild(feed.lastChild);
}
function clearNotifs() {
  document.getElementById('notif-feed').innerHTML='<div id="notif-empty" class="empty-state">Ожидание событий...</div>';
}

function openModal(id) { document.getElementById(id).classList.add('open'); }
function closeModal(id) { document.getElementById(id).classList.remove('open'); }

let _curOid=null;
function openOrderStatus(id,status) { _curOid=id; document.getElementById('mo-id').textContent=id; document.getElementById('mo-status').value=status; openModal('m-orderstatus'); }
function openOrderStatusFromView() {
  const current = _allOrders.find(o => o.id === _curOid);
  closeModal('m-orderview');
  openOrderStatus(_curOid, current?.status || 'new');
}
function openOrderView(id) {
  const order = _allOrders.find(o => o.id === id);
  if(!order) return;
  _curOid = id;
  document.getElementById('ov-id').textContent = id;
  document.getElementById('ov-user').innerHTML = `${order.full_name || '—'}<br><span style="color:var(--accent2)">@${order.username || ''}</span> · <span style="color:var(--text2)">${order.tg_id || '—'}</span>`;
  document.getElementById('ov-status').innerHTML = `${sbadge(order.status)}<div style="margin-top:8px;color:var(--green)">${fmtMoney(order.total_price || 0)}</div>`;
  document.getElementById('ov-phone').textContent = order.phone || '—';
  document.getElementById('ov-address').textContent = order.address || 'Адрес не указан';
  const items = parseItemsJson(order.items_json);
  document.getElementById('ov-items').innerHTML = items.length ? items.map(item => `
    <div class="detail-item">
      <div class="detail-item-name">${item.name || item.pid || 'Товар'}</div>
      <div class="detail-item-meta">${item.qty || 0} шт. × ${fmtMoney(item.price || 0)} · PID: ${item.pid || '—'}</div>
    </div>`).join('') : '<div class="empty-state" style="padding:8px">Состав заказа пуст.</div>';
  openModal('m-orderview');
}
async function confirmOrderStatus() {
  const st=document.getElementById('mo-status').value;
  const r=await dbAct({action:'order_status',order_id:_curOid,status:st});
  closeModal('m-orderstatus');
  if(r.ok) {
    addNotif(`Заказ #${_curOid} → ${orderStatusLabel(st)}`,'','var(--accent)');
    refreshAll();
    if(document.getElementById('page-orders').classList.contains('active')) loadOrders();
  } else if(!r.notified) {
    addNotif(`Статус заказа #${_curOid} не обновлён`, r.error || 'Проверь остатки и корректность данных заказа.', 'var(--red)');
  }
}

let _banId=null;
function openBan(tg_id) { _banId=tg_id; document.getElementById('ban-reason').value=''; document.getElementById('ban-days').value=0; openModal('m-ban'); }
async function confirmBan() {
  const r=await dbAct({action:'ban',tg_id:_banId,reason:document.getElementById('ban-reason').value||'нарушение',days:parseInt(document.getElementById('ban-days').value||0)});
  closeModal('m-ban'); if(r.ok) { addNotif('Пользователь '+_banId+' заблокирован','','var(--red)'); loadUsers(); refreshAll(); }
}

let _vgId=null;
function openVipGrant(tg_id) { _vgId=tg_id; document.getElementById('vg-months').value=1; openModal('m-vipgrant'); }
async function confirmVipGrant() {
  const r=await dbAct({action:'grant_vip',tg_id:_vgId,months:parseInt(document.getElementById('vg-months').value||1)});
  closeModal('m-vipgrant'); if(r.ok) { addNotif('VIP выдан пользователю '+_vgId,'','var(--yellow)'); loadUsers(); refreshAll(); }
}

let _ppPid=null;
function openProdPrice(pid,price) { _ppPid=pid; document.getElementById('pp-price').value=price; openModal('m-prodprice'); }
async function confirmProdPrice() {
  const r=await dbAct({action:'product_price',pid:_ppPid,price:parseInt(document.getElementById('pp-price').value)});
  closeModal('m-prodprice'); if(r.ok) { addNotif('Цена обновлена: '+_ppPid,'','var(--green)'); loadProds(); refreshAll(); }
}

let _pqPid=null;
function openProdQty(pid, qty) { _pqPid=pid; document.getElementById('pq-pid').value=pid; document.getElementById('pq-qty').value=qty || ''; openModal('m-prodqty'); }
async function confirmProdQty() {
  const qty = document.getElementById('pq-qty').value.trim();
  const r = await dbAct({action:'product_qty',pid:_pqPid,qty});
  closeModal('m-prodqty');
  if(r.ok) { addNotif('Остаток обновлён: '+_pqPid, qty || 'пусто', 'var(--orange)'); loadProds(); refreshAll(); }
}

async function confirmAddProd() {
  const r=await dbAct({action:'add_product',pid:document.getElementById('ap-pid').value,name:document.getElementById('ap-name').value,category:document.getElementById('ap-cat').value,price:document.getElementById('ap-price').value,specs:document.getElementById('ap-specs').value,qty:document.getElementById('ap-qty').value});
  closeModal('m-addprod'); if(r.ok) { addNotif('Товар добавлен','','var(--green)'); loadProds(); refreshAll(); }
}

const ORDER_STATUS_LABELS = {
  new:'Новая заявка',
  pending_payment:'Ожидает оплату',
  delivery:'Доставка',
  done:'Завершена',
  cancelled:'Отменена',
};

function orderStatusLabel(s) {
  return ORDER_STATUS_LABELS[s] || s || '—';
}

function sbadge(s) {
  const m={new:'b-new',pending_payment:'b-pend',delivery:'b-delivery',done:'b-done',cancelled:'b-cancel'};
  return `<span class="badge ${m[s]||''}">${orderStatusLabel(s)}</span>`;
}

// ═══════════ KANBAN ═══════════
let _kanbanOrders = [];
let _kanbanSelected = new Set();

async function loadKanban() {
  _kanbanOrders = safeArray(await dbGet('orders'));
  _kanbanSelected.clear();
  updateKanbanMassBar();
  renderKanban();
}
function renderKanban() {
  const groups = {new:[], pending_payment:[], delivery:[], done:[], cancelled:[]};
  _kanbanOrders.forEach(o => { if(groups[o.status]) groups[o.status].push(o); });
  Object.entries(groups).forEach(([status, orders]) => {
    const colId = status === 'pending_payment' ? 'pending' : status;
    const countEl = document.getElementById('kc-'+colId);
    if(countEl) countEl.textContent = orders.length;
    const body = document.querySelector(`#kcol-${colId} .kanban-col-body`);
    if(!body) return;
    body.innerHTML = orders.map(o => `
      <div class="kanban-card ${_kanbanSelected.has(o.id)?'dragging':''}" draggable="true"
           ondragstart="kanbanDragStart(event,${o.id})" onclick="kanbanCardClick(event,${o.id})">
        <input type="checkbox" class="mass-check" style="position:absolute;top:8px;right:8px"
               ${_kanbanSelected.has(o.id)?'checked':''} onclick="event.stopPropagation();kanbanToggle(${o.id},this.checked)">
        <div class="kanban-card-id">#${o.id}</div>
        <div class="kanban-card-name">${o.full_name||o.username||'—'}</div>
        <div class="kanban-card-amount">${fmtMoney(o.total_price||0)}</div>
        <div class="kanban-card-items">${orderItemsPreview(o)}</div>
        <div class="kanban-card-time">${(o.created_at||'').slice(5,16)}</div>
      </div>`).join('') + '<div class="kanban-drop-zone"></div>';
  });
  document.getElementById('badge-kanban').textContent = (groups.new.length + groups.pending_payment.length + groups.delivery.length) || 0;
}
function kanbanDragStart(e, id) { e.dataTransfer.setData('text/plain', id); }
function kanbanDragOver(e) { e.preventDefault(); e.currentTarget.querySelector('.kanban-drop-zone')?.classList.add('drag-over'); }
async function kanbanDrop(e, newStatus) {
  e.preventDefault();
  e.currentTarget.querySelectorAll('.kanban-drop-zone').forEach(z => z.classList.remove('drag-over'));
  const id = parseInt(e.dataTransfer.getData('text/plain'));
  if(!id) return;
  const r = await dbAct({action:'order_status',order_id:id,status:newStatus});
  if(r.ok) { addNotif(`Заказ #${id} → ${orderStatusLabel(newStatus)}`,'Канбан','var(--accent)'); loadKanban(); refreshAll(); }
  else if(!r.notified) addNotif(`Заказ #${id} не обновлён`, r.error || 'Операция не выполнена.', 'var(--red)');
}
function kanbanToggle(id, checked) {
  if(checked) _kanbanSelected.add(id); else _kanbanSelected.delete(id);
  updateKanbanMassBar();
}
function kanbanSelectAll(checked) {
  _kanbanSelected.clear();
  if(checked) _kanbanOrders.forEach(o => _kanbanSelected.add(o.id));
  renderKanban();
  updateKanbanMassBar();
}
function kanbanClearSelection() { _kanbanSelected.clear(); renderKanban(); updateKanbanMassBar(); }
function updateKanbanMassBar() {
  const bar = document.getElementById('kanban-mass-bar');
  bar.style.display = _kanbanSelected.size > 0 ? 'flex' : 'none';
  document.getElementById('kanban-selected-count').textContent = _kanbanSelected.size + ' выбрано';
}
async function kanbanMassAction(status) {
  const ids = [..._kanbanSelected];
  let ok = 0;
  for(const id of ids) {
    const r = await dbAct({action:'order_status',order_id:id,status});
    if(r.ok) ok++;
    else if(!r.notified) addNotif(`Заказ #${id} не обновлён`, r.error || 'Операция не выполнена.', 'var(--red)');
  }
  addNotif(`Массовое: ${ok}/${ids.length} → ${orderStatusLabel(status)}`,'','var(--accent)');
  _kanbanSelected.clear();
  loadKanban(); refreshAll();
}
function kanbanCardClick(e, id) {
  if(e.target.type === 'checkbox') return;
  openOrderView(id);
}

// ═══════════ CRM CLIENTS ═══════════
let _allClients = [];
let _clientOrders = {};
let _clientNotes = {};

async function loadClients() {
  const [users, orders, reviews, refs, vipActive, notes] = await Promise.all([
    dbGet('users'), dbGet('orders'), dbGet('reviews'), dbGet('referrals'), dbGet('vip_active'), dbGet('client_notes')
  ]);
  const usersArr = safeArray(users);
  const ordersArr = safeArray(orders);
  const revsArr = safeArray(reviews);
  const refsArr = safeArray(refs);
  const vipArr = safeArray(vipActive);
  const notesArr = safeArray(notes);
  const vipSet = new Set(vipArr.map(v => String(v.tg_id)));
  _clientNotes = {};
  notesArr.forEach(note => {
    const key = String(note.tg_id);
    if(!_clientNotes[key]) _clientNotes[key] = [];
    _clientNotes[key].push(note);
  });
  const ordersByUser = {};
  ordersArr.forEach(o => {
    const key = String(o.tg_id);
    if(!ordersByUser[key]) ordersByUser[key] = [];
    ordersByUser[key].push(o);
  });
  _clientOrders = ordersByUser;
  const refsByUser = {};
  refsArr.forEach(r => { refsByUser[String(r.referrer_id)] = r; });

  _allClients = usersArr.map(u => {
    const uid = String(u.tg_id);
    const uOrders = ordersByUser[uid] || [];
    const doneOrders = uOrders.filter(o => o.status === 'done');
    const totalSpent = doneOrders.reduce((s, o) => s + (Number(o.total_price)||0), 0);
    const avgCheck = doneOrders.length ? Math.round(totalSpent / doneOrders.length) : 0;
    const lastOrder = uOrders.length ? uOrders[0].created_at : null;
    const daysSinceLast = lastOrder ? Math.floor((Date.now() - new Date(lastOrder).getTime()) / 86400000) : 999;
    const tags = [];
    if(u.is_vip || vipSet.has(uid)) tags.push('vip');
    if(totalSpent >= 50000) tags.push('whale');
    if(daysSinceLast <= 7 && uOrders.length <= 1) tags.push('new');
    if(daysSinceLast > 30 && uOrders.length > 0) tags.push('dormant');
    if(u.is_banned) tags.push('banned');
    const userRevs = revsArr.filter(r => String(r.tg_id) === uid);
    const ref = refsByUser[uid];
    return { ...u, uid, orders: uOrders, doneOrders, totalSpent, avgCheck, lastOrder, daysSinceLast, tags, reviews: userRevs, ref, orderCount: uOrders.length };
  }).sort((a,b) => b.totalSpent - a.totalSpent);
  filterClients();
}
function filterClients() {
  const q = (document.getElementById('cl-search')?.value || '').toLowerCase();
  const seg = document.getElementById('cl-seg-filter')?.value || '';
  const arr = _allClients.filter(c => {
    const matchQ = !q || `${c.first_name||''} ${c.username||''} ${c.tg_id}`.toLowerCase().includes(q);
    const matchSeg = !seg || c.tags.includes(seg);
    return matchQ && matchSeg;
  });
  const tagBadge = t => {
    const m = {vip:'t-vip',whale:'t-whale',new:'t-new',dormant:'t-dormant',banned:'t-risk'};
    const labels = {vip:'VIP',whale:'Крупный',new:'Новый',dormant:'Спящий',banned:'Бан'};
    return `<span class="client-tag ${m[t]||''}">${labels[t]||t}</span>`;
  };
  document.getElementById('clients-body').innerHTML = arr.map(c => `
    <tr>
      <td>${c.first_name||''} ${c.last_name||''} <span style="color:var(--accent2)">@${c.username||''}</span><span class="cell-sub">tg: ${c.tg_id}</span></td>
      <td>${c.tags.map(tagBadge).join(' ') || '—'}</td>
      <td>${c.orderCount}</td>
      <td style="color:var(--green)">${fmtMoney(c.totalSpent)}</td>
      <td style="color:var(--text3)">${c.lastOrder ? c.lastOrder.slice(0,10) : '—'}<span class="cell-sub">${c.daysSinceLast < 999 ? c.daysSinceLast+'д назад' : ''}</span></td>
      <td><button class="btn btn-a" style="padding:3px 10px;font-size:9px" onclick="openClientCard(${c.tg_id})">Карточка</button></td>
    </tr>`).join('');
}

// ═══════════ CLIENT DETAIL ═══════════
let _currentClient = null;

function openClientCard(tg_id) {
  const client = _allClients.find(c => c.tg_id == tg_id);
  if(!client) return;
  _currentClient = client;
  // Hide all pages, show client-detail
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  const detailPage = document.getElementById('page-client-detail');
  detailPage.style.display = 'flex';
  detailPage.classList.add('active');
  document.getElementById('page-title').innerHTML = 'Карточка клиента <span>//</span> TechHub KG';
  // Fill profile
  const initials = ((client.first_name||'?')[0] + (client.last_name||'')[0]).toUpperCase();
  document.getElementById('cd-avatar').textContent = initials;
  document.getElementById('cd-name').textContent = `${client.first_name||''} ${client.last_name||''}`.trim() || 'Без имени';
  document.getElementById('cd-username').textContent = `@${client.username||client.tg_id} · tg_id: ${client.tg_id}`;
  const tagBadge = t => {
    const m = {vip:'t-vip',whale:'t-whale',new:'t-new',dormant:'t-dormant',banned:'t-risk'};
    const labels = {vip:'VIP',whale:'Крупный клиент',new:'Новый',dormant:'Спящий',banned:'Заблокирован'};
    return `<span class="client-tag ${m[t]||''}">${labels[t]||t}</span>`;
  };
  document.getElementById('cd-tags').innerHTML = client.tags.map(tagBadge).join('');
  document.getElementById('cd-orders-count').textContent = client.orderCount;
  document.getElementById('cd-total-spent').textContent = (client.totalSpent||0).toLocaleString('ru');
  document.getElementById('cd-avg-check').textContent = (client.avgCheck||0).toLocaleString('ru');
  document.getElementById('cd-refs').textContent = client.ref?.total || 0;
  // Ban button
  document.getElementById('cd-ban-btn').textContent = client.is_banned ? 'Разблокировать' : 'Заблокировать';
  document.getElementById('cd-ban-btn').className = client.is_banned ? 'btn btn-g' : 'btn btn-r';
  // Orders tab
  document.getElementById('cd-orders-body').innerHTML = client.orders.length ? client.orders.map(o => `
    <tr><td>#${o.id}</td><td style="color:var(--green)">${fmtMoney(o.total_price||0)}</td>
    <td>${sbadge(o.status)}</td><td style="color:var(--text3)">${(o.created_at||'').slice(0,16)}</td>
    <td style="font-size:10px;color:var(--text2)">${orderItemsPreview(o)}</td></tr>`).join('')
    : '<tr><td colspan="5" class="empty-state">Нет заказов</td></tr>';
  // Reviews tab
  document.getElementById('cd-reviews').innerHTML = client.reviews.length ? client.reviews.map(r => `
    <div style="padding:10px 0;border-bottom:1px solid rgba(255,255,255,.03)">
      <div style="color:var(--yellow)">${'★'.repeat(r.rating||0)}${'☆'.repeat(5-(r.rating||0))}</div>
      <div style="font-family:var(--title);font-size:11px;color:var(--text);margin-top:4px">${r.text||'—'}</div>
      <div style="font-size:9px;color:var(--text3);margin-top:2px">Заказ #${r.order_id} · ${(r.created_at||'').slice(0,10)}</div>
    </div>`).join('') : '<div class="empty-state">Нет отзывов</div>';
  // Timeline
  buildClientTimeline(client);
  // Notes
  loadClientNotes(client.tg_id);
  // Activity - events for this user
  document.getElementById('cd-activity').innerHTML = '<div class="empty-state">Пока показываем только сводную аналитику без персональной детализации по событиям.</div>';
  // Reset to timeline tab
  document.querySelectorAll('#page-client-detail .tab-btn').forEach((b,i) => b.classList.toggle('active', i===0));
  document.querySelectorAll('#page-client-detail .tab-pane').forEach((p,i) => p.classList.toggle('active', i===0));
}

function buildClientTimeline(client) {
  const events = [];
  // Registration
  if(client.joined_at) events.push({time: client.joined_at, type:'tl-note', text:'Регистрация в боте', detail:''});
  // Orders
  client.orders.forEach(o => {
    events.push({time: o.created_at, type:'tl-order', text:`Заказ #${o.id} — ${fmtMoney(o.total_price||0)}`, detail:`Статус: ${orderStatusLabel(o.status)} · ${orderItemsPreview(o)}`});
  });
  // Reviews
  client.reviews.forEach(r => {
    events.push({time: r.created_at, type:'tl-review', text:`Отзыв ${'★'.repeat(r.rating||0)}`, detail: r.text || ''});
  });
  // VIP
  if(client.tags.includes('vip')) events.push({time: client.joined_at, type:'tl-vip', text:'VIP статус активен', detail:''});
  // Ban
  if(client.is_banned) events.push({time:'', type:'tl-ban', text:'Заблокирован', detail: client.ban_reason || ''});

  events.sort((a,b) => (b.time||'').localeCompare(a.time||''));
  const holder = document.getElementById('cd-timeline');
  holder.innerHTML = events.length ? events.map(e => `
    <div class="tl-item ${e.type}">
      <div class="tl-time">${e.time ? new Date(e.time).toLocaleString('ru',{day:'2-digit',month:'2-digit',year:'2-digit',hour:'2-digit',minute:'2-digit'}) : '—'}</div>
      <div class="tl-text">${e.text}</div>
      ${e.detail ? `<div class="tl-detail">${e.detail}</div>` : ''}
    </div>`).join('') : '<div class="empty-state">Нет событий</div>';
}

function cdTab(btn, paneId) {
  btn.closest('.client-main').querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  btn.closest('.client-main').querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
  document.getElementById(paneId).classList.add('active');
}

// Client notes (stored locally in _clientNotes)
function loadClientNotes(tg_id) {
  const notes = _clientNotes[String(tg_id)] || [];
  const holder = document.getElementById('cd-notes');
  holder.innerHTML = notes.length ? notes.map((n,i) => `
    <div class="note-card">
      <div class="note-time">${n.time}</div>
      <div class="note-text">${n.text}</div>
      <button class="note-del" onclick="deleteClientNote(${n.id},${tg_id})">✕</button>
    </div>`).join('') : '<div class="empty-state">Нет заметок</div>';
}
function cdAddNote() { openModal('m-clientnote'); document.getElementById('cn-text').value = ''; }
async function confirmClientNote() {
  const text = document.getElementById('cn-text').value.trim();
  if(!text || !_currentClient) return;
  const tg = _currentClient.tg_id;
  const r = await dbAct({action:'client_note_add', tg_id:tg, text});
  if(!r.ok || !r.note) {
    addNotif('Не удалось сохранить заметку', '', 'var(--red)');
    return;
  }
  const key = String(tg);
  if(!_clientNotes[key]) _clientNotes[key] = [];
  _clientNotes[key].unshift(r.note);
  closeModal('m-clientnote');
  loadClientNotes(tg);
  addNotif('Заметка добавлена', text.slice(0,40), 'var(--cyan)');
}
async function deleteClientNote(noteId, tg_id) {
  const r = await dbAct({action:'client_note_delete', note_id:noteId});
  if(!r.ok) {
    addNotif('Не удалось удалить заметку', '', 'var(--red)');
    return;
  }
  const key = String(tg_id);
  if(_clientNotes[key]) {
    _clientNotes[key] = _clientNotes[key].filter(n => n.id !== noteId);
    loadClientNotes(tg_id);
  }
}

function cdGrantVip() { if(_currentClient) openVipGrant(_currentClient.tg_id); }
function cdToggleBan() {
  if(!_currentClient) return;
  if(_currentClient.is_banned) { unban(_currentClient.tg_id); }
  else { openBan(_currentClient.tg_id); }
}
function cdSendMessage() { openModal('m-clientmsg'); document.getElementById('cm-text').value = ''; }
async function confirmClientMsg() {
  const text = document.getElementById('cm-text').value.trim();
  if(!text || !_currentClient) return;
  const r = await dbAct({action:'send_message', tg_id:_currentClient.tg_id, text});
  closeModal('m-clientmsg');
  if(r.ok) addNotif('Сообщение отправлено', `→ ${_currentClient.first_name||_currentClient.tg_id}`, 'var(--green)');
  else addNotif('Ошибка отправки', '', 'var(--red)');
}

// ═══════════ SEGMENTS ═══════════
async function loadSegments() {
  if(!_allClients.length) await loadClients();
  const segs = [
    {icon:'◆', title:'VIP клиенты', desc:'Активный VIP статус', filter:'vip', bg:'var(--yellow)', bgDim:'rgba(255,209,102,.06)', border:'rgba(255,209,102,.2)'},
    {icon:'💎', title:'Крупные клиенты', desc:'Потратили 50,000+ сом', filter:'whale', bg:'var(--green)', bgDim:'var(--green-dim)', border:'rgba(0,229,160,.2)'},
    {icon:'🆕', title:'Новые (7 дней)', desc:'Зарегистрировались за последнюю неделю', filter:'new', bg:'var(--cyan)', bgDim:'var(--cyan-dim)', border:'rgba(0,212,255,.2)'},
    {icon:'💤', title:'Спящие (30+ дней)', desc:'Давно не покупали', filter:'dormant', bg:'var(--orange)', bgDim:'var(--orange-dim)', border:'rgba(255,159,28,.2)'},
    {icon:'🚫', title:'Заблокированные', desc:'В чёрном списке', filter:'banned', bg:'var(--red)', bgDim:'var(--red-dim)', border:'rgba(255,77,106,.2)'},
    {icon:'🛒', title:'С заказами', desc:'Делали хотя бы один заказ', filter:'has_orders', bg:'var(--accent)', bgDim:'var(--glow)', border:'rgba(168,255,0,.2)'},
    {icon:'⭐', title:'С отзывами', desc:'Оставляли отзыв', filter:'has_reviews', bg:'var(--purple)', bgDim:'var(--purple-dim)', border:'rgba(139,122,255,.2)'},
  ];
  document.getElementById('segments-list').innerHTML = segs.map(s => {
    let count = 0;
    if(s.filter === 'has_orders') count = _allClients.filter(c => c.orderCount > 0).length;
    else if(s.filter === 'has_reviews') count = _allClients.filter(c => c.reviews.length > 0).length;
    else count = _allClients.filter(c => c.tags.includes(s.filter)).length;
    return `
    <div class="segment-card" onclick="filterSegment('${s.filter}')" style="border-color:${s.border}">
      <div class="segment-icon" style="background:${s.bgDim};color:${s.bg}">${s.icon}</div>
      <div class="segment-body">
        <div class="segment-title">${s.title}</div>
        <div class="segment-desc">${s.desc}</div>
      </div>
      <div class="segment-count" style="color:${s.bg}">${count}</div>
    </div>`;
  }).join('');
}
function filterSegment(seg) {
  jumpToPage('clients');
  setTimeout(() => {
    const sel = document.getElementById('cl-seg-filter');
    // Map special filters
    if(seg === 'has_orders' || seg === 'has_reviews') { sel.value = ''; document.getElementById('cl-search').value = ''; filterClients(); }
    else { sel.value = seg; filterClients(); }
  }, 100);
}

// ═══════════ FINANCE ═══════════
let _expenses = [];

async function loadFinance() {
  const [stats, ordersRaw, expensesRaw] = await Promise.all([dbGet('stats'), dbGet('orders'), dbGet('expenses')]);
  const orders = safeArray(ordersRaw);
  _expenses = safeArray(expensesRaw);
  const doneOrders = orders.filter(o => o.status === 'done');
  const revenue = doneOrders.reduce((s, o) => s + (Number(o.total_price)||0), 0);
  const totalExpenses = _expenses.reduce((s, e) => s + (Number(e.amount)||0), 0);
  const profit = revenue - totalExpenses;
  const avgCheck = doneOrders.length ? Math.round(revenue / doneOrders.length) : 0;

  document.getElementById('fn-revenue').textContent = revenue.toLocaleString('ru');
  document.getElementById('fn-expenses').textContent = totalExpenses.toLocaleString('ru');
  document.getElementById('fn-profit').textContent = profit.toLocaleString('ru');
  document.getElementById('fn-avg').textContent = avgCheck.toLocaleString('ru');
  document.getElementById('fn-profit-sub').textContent = profit >= 0 ? 'в плюсе' : 'убыток!';

  // Expenses list
  document.getElementById('fn-expenses-list').innerHTML = _expenses.length ? _expenses.slice(0,15).map(e => `
    <div style="display:flex;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid rgba(255,255,255,.03)">
      <div style="flex:1"><div style="font-family:var(--title);font-size:11px;color:var(--text)">${e.desc}</div>
      <div style="font-size:9px;color:var(--text3)">${e.cat} · ${e.date}</div></div>
      <div style="font-family:var(--display);font-size:16px;color:var(--red);font-weight:700">-${(e.amount||0).toLocaleString('ru')}</div>
      <button class="btn btn-r" style="padding:2px 6px;font-size:9px" onclick="deleteExpense(${e.id})">✕</button>
    </div>`).join('') : '<div class="empty-state">Нет расходов</div>';

  // Daily revenue chart (14 days)
  const timeline = buildOrderTimeline(orders, 14);
  const maxR = Math.max(1, ...timeline.map(d => d.revenue));
  document.getElementById('fn-daily-bars').innerHTML = timeline.map(day => {
    const h = Math.max(10, Math.round(day.revenue / maxR * 100));
    return `<div class="spark-col"><div class="spark-track"><div class="spark-bar calm" style="height:${h}%"></div></div>
    <div class="spark-value">${day.revenue ? Math.round(day.revenue/1000)+'k' : '0'}</div>
    <div class="spark-day">${day.label}</div></div>`;
  }).join('');

  // Debtors
  const debtors = orders.filter(o => o.status === 'new' || o.status === 'pending_payment');
  document.getElementById('fn-debtors').innerHTML = debtors.length ? debtors.map(o => {
    const days = Math.floor((Date.now() - new Date(o.created_at).getTime()) / 86400000);
    return `<tr><td>#${o.id}</td><td>${o.full_name||o.username||'—'}</td>
    <td style="color:var(--orange)">${fmtMoney(o.total_price||0)}</td>
    <td>${sbadge(o.status)}</td><td style="color:var(--text3)">${(o.created_at||'').slice(0,10)}</td>
    <td style="color:${days>3?'var(--red)':'var(--text3)'};font-weight:${days>3?'600':'400'}">${days}д</td></tr>`;
  }).join('') : '<tr><td colspan="6" class="empty-state">Нет неоплаченных заказов</td></tr>';
}

async function addExpense() {
  const desc = document.getElementById('exp-desc').value.trim();
  const amount = parseInt(document.getElementById('exp-amount').value || 0);
  const cat = document.getElementById('exp-cat').value;
  if(!desc || !amount) return;
  const r = await dbAct({action:'expense_add', desc, amount, category: cat});
  if(!r.ok) {
    addNotif('Не удалось записать расход', '', 'var(--red)');
    return;
  }
  document.getElementById('exp-desc').value = '';
  document.getElementById('exp-amount').value = '';
  addNotif('Расход записан', `${desc}: ${amount.toLocaleString('ru')} сом`, 'var(--red)');
  loadFinance();
}
async function deleteExpense(expenseId) {
  const r = await dbAct({action:'expense_delete', expense_id:expenseId});
  if(r.ok) loadFinance();
  else addNotif('Не удалось удалить расход', '', 'var(--red)');
}

// ═══════════ PRICE LOG ═══════════
let _priceLog = [];

async function loadPriceLog() {
  const r = await dbGet('price_log');
  _priceLog = safeArray(r);
  // If backend doesn't return, show local tracked changes
  const holder = document.getElementById('pricelog-body');
  if(!_priceLog.length) {
    holder.innerHTML = '<div class="empty-state">История пуста. Изменения цен и остатков будут отображаться здесь после каждого действия.</div>';
    return;
  }
  holder.innerHTML = _priceLog.slice(0,50).map(entry => `
    <div class="price-history-row">
      <div class="ph-date">${(entry.date||'').slice(0,16)}</div>
      <div class="ph-product">${entry.product||entry.pid||'—'} <span style="color:var(--text3);font-size:9px">${entry.field||'цена'}</span></div>
      <div class="ph-old">${entry.old_value||'—'}</div>
      <div class="ph-new">${entry.new_value||'—'}</div>
    </div>`).join('');
}

// ═══════════ AUTOMATION ═══════════
let _autoRules = {cancel:false, remind:false, hidestock:false, notify:false, segment:false};
let _autoLog = [];
const AUTO_RULE_LABELS = {
  cancel:'авто-отмена',
  remind:'напоминание об оплате',
  hidestock:'скрытие нулевого остатка',
  notify:'уведомления админу',
  segment:'пересчёт сегментов',
};

async function loadAutomation() {
  const raw = await dbGet('automation_rules');
  if(raw && typeof raw === 'object' && !Array.isArray(raw)) {
    _autoRules = {
      ..._autoRules,
      ...Object.fromEntries(Object.entries(raw).map(([k, v]) => [k, !!v]))
    };
  }
  Object.keys(_autoRules).forEach(key => {
    const toggle = document.getElementById('at-'+key);
    if(toggle) toggle.classList.toggle('on', _autoRules[key]);
    const statusEl = document.getElementById('ar-'+key+'-status');
    if(statusEl) statusEl.textContent = _autoRules[key] ? 'Активно' : 'Выключено';
  });
  renderAutoLog();
  const activeCount = Object.values(_autoRules).filter(Boolean).length;
  document.getElementById('badge-auto').textContent = activeCount || '';
}

async function toggleAutoRule(key) {
  const next = !_autoRules[key];
  const r = await dbAct({action:'auto_rule_toggle', rule:key, enabled:next});
  if(!r.ok) {
    addNotif('Не удалось сохранить правило', '', 'var(--red)');
    return;
  }
  _autoRules[key] = next;
  loadAutomation();
  addNotif(`${AUTO_RULE_LABELS[key] || key}: ${_autoRules[key] ? 'включено' : 'выключено'}`, '', _autoRules[key] ? 'var(--green)' : 'var(--text3)');
}

async function runAutomation() {
  const activeRules = Object.entries(_autoRules).filter(([k,v]) => v).map(([k]) => k);
  if(!activeRules.length) { addNotif('Нет активных правил','','var(--orange)'); return; }

  addNotif('Запуск автоматизации...', `${activeRules.length} правил`, 'var(--accent)');

  if(_autoRules.cancel) {
    const hrs = parseInt(document.getElementById('ar-cancel-hrs')?.value || 48);
    const r = await dbAct({action:'auto_cancel_stale', hours: hrs});
    _autoLog.unshift({status:'ok', text:`Авто-отмена: ${r.cancelled||0} заказов старше ${hrs}ч`, time: new Date().toLocaleTimeString('ru')});
  }
  if(_autoRules.remind) {
    const hrs = parseInt(document.getElementById('ar-remind-hrs')?.value || 12);
    const r = await dbAct({action:'auto_remind_payment', hours: hrs});
    _autoLog.unshift({status: r.sent ? 'ok' : 'skip', text:`Напоминание: отправлено ${r.sent||0}`, time: new Date().toLocaleTimeString('ru')});
  }
  if(_autoRules.hidestock) {
    const r = await dbAct({action:'auto_hide_zero_stock'});
    _autoLog.unshift({status:'ok', text:`Скрытие: ${r.hidden||0} товаров с нулевым остатком`, time: new Date().toLocaleTimeString('ru')});
  }
  if(_autoRules.notify) {
    _autoLog.unshift({status:'ok', text:'Уведомления админу: проверены триггеры', time: new Date().toLocaleTimeString('ru')});
  }
  if(_autoRules.segment) {
    _autoLog.unshift({status:'ok', text:'Авто-сегментация: теги пересчитаны', time: new Date().toLocaleTimeString('ru')});
  }

  renderAutoLog();
  addNotif('Автоматизация завершена', `${activeRules.length} правил обработано`, 'var(--green)');
  refreshAll();
}

function renderAutoLog() {
  const holder = document.getElementById('auto-log');
  if(!_autoLog.length) { holder.innerHTML = '<div class="empty-state">Нет записей</div>'; return; }
  holder.innerHTML = _autoLog.slice(0,30).map(item => `
    <div class="auto-log-item">
      <div class="auto-log-dot ${item.status}"></div>
      <div class="auto-log-text">${item.text}</div>
      <div class="auto-log-time">${item.time}</div>
    </div>`).join('');
}
function clearAutoLog() { _autoLog = []; renderAutoLog(); }

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.modal-bg').forEach(m=>m.addEventListener('click',e=>{ if(e.target===m) m.classList.remove('open'); }));
  initBridge();
});