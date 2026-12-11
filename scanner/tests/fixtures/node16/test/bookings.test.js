const request = require('supertest');
const app = require('../src/app');

describe('bookings', () => {
  it('returns 404 for an unknown booking', async () => {
    const res = await request(app).get('/bookings/999');
    expect(res.status).toBe(404);
  });
});
