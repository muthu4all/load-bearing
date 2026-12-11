const store = new Map();
let next = 1;

async function find(id) {
  return store.get(String(id)) || null;
}

async function create(data) {
  const id = String(next++);
  const booking = { id, ...data, status: 'booked' };
  store.set(id, booking);
  return booking;
}

module.exports = { find, create };
