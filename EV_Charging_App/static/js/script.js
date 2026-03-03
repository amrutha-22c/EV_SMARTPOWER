function ajaxGet(url, cb){
  fetch(url).then(r=>r.json()).then(cb).catch(e=>console.error(e));
}

// placeholder: could be extended to disable booked slots per bay/date
document.addEventListener('DOMContentLoaded', ()=>{
  const bookingForm = document.getElementById('bookingForm');
  if(bookingForm){
    bookingForm.addEventListener('submit', function(e){
      const bayId = document.getElementById('bay_id').value;
      if(!bayId){
        e.preventDefault(); alert('Please select an available bay first.');
      }
    });
  }
});

// --- Dashboard V2 behavior ---
window.initDashboardV2 = function(){
  const bayMap = document.getElementById('bayMap');
  const selectedBayEl = document.getElementById('selectedBay');
  const timeSlotsEl = document.getElementById('timeSlots');
  const bookingDate = document.getElementById('bookingDate');
  const durationSelect = document.getElementById('durationSelect');
  const vehicleType = document.getElementById('vehicleType');
  const confirmBtn = document.getElementById('confirmBtn');

  let bays = [];
  let selectedBay = null;
  let selectedTime = null;

  function renderBays(data){
    bays = data;
    bayMap.innerHTML = '';
    // grid of cards
    data.forEach(b=>{
      const card = document.createElement('div'); card.className = 'bay-card-v2';
      card.dataset.id = b.id; card.dataset.status = b.status;
      if(b.status==='AVAILABLE') card.classList.add('available');
      if(b.status==='OCCUPIED') card.classList.add('occupied');
      if(b.status==='CHARGING') card.classList.add('charging');

      card.innerHTML = `
        <div class="bay-top"><div class="slot">${b.label}</div><div class="dot ${statusClass(b.status)}"></div></div>
        <div class="bay-body">
          <div class="connector">${b.connector}</div>
          <div class="power">${b.power} kW</div>
        </div>`;

      if(b.status==='AVAILABLE'){
        card.addEventListener('click', ()=>selectBay(b, card));
      } else {
        card.classList.add('disabled');
      }
      bayMap.appendChild(card);
    });
  }

  function statusClass(st){
    if(st==='AVAILABLE') return 'green';
    if(st==='OCCUPIED') return 'red';
    if(st==='CHARGING') return 'yellow';
    return 'gray';
  }

  function selectBay(b, cardEl){
    // clear previous
    document.querySelectorAll('.bay-card-v2.selected').forEach(x=>x.classList.remove('selected'));
    cardEl.classList.add('selected');
    selectedBay = b; selectedTime = null; updateBookingPanel();
    // refresh time slots availability for this bay/date
    generateTimeSlots();
  }

  function updateBookingPanel(){
    if(selectedBay){
      selectedBayEl.textContent = `${selectedBay.label} — ${selectedBay.connector} · ${selectedBay.power} kW`;
      confirmBtn.disabled = !selectedTime;
    } else {
      selectedBayEl.textContent = 'No bay selected';
      confirmBtn.disabled = true;
    }
  }

  function toMinutes(t){const p=t.split(':');return parseInt(p[0])*60+parseInt(p[1]);}

  function generateTimeSlots(){
    timeSlotsEl.innerHTML = '';
    // default working hours 08:00 to 20:00 (last start 20:00 if duration 30)
    const start = 8*60; const end = 20*60; // inclusive end for start times
    for(let m=start; m<=end; m+=30){
      const hh = String(Math.floor(m/60)).padStart(2,'0');
      const mm = String(m%60).padStart(2,'0');
      const label = `${hh}:${mm}`;
      const btn = document.createElement('button'); btn.className='time-btn'; btn.textContent=label; btn.dataset.time=label;
      btn.addEventListener('click', ()=>{
        // select time only if available
        if(btn.disabled) return;
        document.querySelectorAll('.time-btn.selected').forEach(x=>x.classList.remove('selected'));
        btn.classList.add('selected');
        selectedTime = label; updateBookingPanel();
      });
      timeSlotsEl.appendChild(btn);
    }
    // after render, fetch existing bookings to disable overlaps
    refreshDisabledSlots();
  }

  function refreshDisabledSlots(){
    // enable all
    document.querySelectorAll('.time-btn').forEach(b=>{b.disabled=false; b.classList.remove('disabled')});
    if(!selectedBay) return;
    const date = bookingDate.value;
    if(!date) return;
    fetch(`/api/bookings?bay_id=${selectedBay.id}&date=${date}`, {credentials: 'same-origin'}).then(r=>{ if(!r.ok) throw new Error('Failed to fetch bookings'); return r.json(); }).then(existing=>{
      const blocks = existing.map(e=>({start: toMinutes(e.start_time), end: toMinutes(e.start_time)+parseInt(e.duration)}));
      const duration = parseInt(durationSelect.value || '30');
      document.querySelectorAll('.time-btn').forEach(btn=>{
        const s = toMinutes(btn.dataset.time); const e = s + duration;
        if(e>21*60) { btn.disabled=true; btn.classList.add('disabled'); return; }
        for(const blk of blocks){ if(!(e<=blk.start || s>=blk.end)){ btn.disabled=true; btn.classList.add('disabled'); break; } }
      });
    }).catch(e=>console.error(e));
  }

  // events
  bookingDate.addEventListener('change', ()=>{ if(selectedBay) refreshDisabledSlots(); });
  durationSelect.addEventListener('change', ()=>{ if(selectedBay) refreshDisabledSlots(); });

  confirmBtn.addEventListener('click', ()=>{
    if(!selectedBay) return alert('Select a bay');
    if(!bookingDate.value) return alert('Select date');
    if(!selectedTime) return alert('Select start time');
    const payload = {
      bay_id: selectedBay.id,
      date: bookingDate.value,
      start_time: selectedTime,
      duration: parseInt(durationSelect.value),
      vehicle_type: vehicleType.value
    };
    confirmBtn.disabled = true; confirmBtn.textContent = 'Booking...';
    fetch('/api/book', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload), credentials:'same-origin'})
      .then(r=>r.json().then(j=>({ok:r.ok, body:j}))).then(res=>{
        if(!res.ok) throw new Error(res.body.error||'Booking failed');
        // redirect to booking confirmation page
        window.location.href = `/booking/${res.body.booking_id}`;
        // refresh map to show changed status (in background)
        const loc = document.getElementById('locationSelect').value;
        if(loc) fetch(`/api/bays?location=${loc}`, {credentials: 'same-origin'}).then(r=>{ if(!r.ok) throw new Error('Failed to load bays'); return r.json(); }).then(renderBays).catch(e=>console.error(e));
      }).catch(err=>{alert(err.message);}).finally(()=>{confirmBtn.disabled=false; confirmBtn.textContent='Confirm Booking'});

    // close handler for the success container
    document.getElementById('closeSuccess').addEventListener('click', function(){
      document.getElementById('bookingSuccess').classList.add('hidden');
    });
    // view bookings link goes to admin/bookings (or dashboard bookings view)
    document.getElementById('viewBooking').addEventListener('click', function(e){
      e.preventDefault(); window.location.href = '/admin';
    });
  });

  // expose render for external call
  window.renderBays = renderBays;
};
