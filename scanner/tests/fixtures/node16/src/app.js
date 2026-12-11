const express = require('express');
const jwt = require('jsonwebtoken');
const winston = require('winston');
const bookings = require('./bookings');

const logger = winston.createLogger({
  level: 'info',
  format: winston.format.json(),
  transports: [new winston.transports.Console()],
});

const app = express();
app.use(express.json());

app.use((req, res, next) => {
  req.requestId = req.get('x-request-id') || String(Date.now());
  logger.info('request', { requestId: req.requestId, path: req.path });
  next();
});

app.get('/bookings/:id', async (req, res) => {
  const booking = await bookings.find(req.params.id);
  if (!booking) return res.status(404).json({ error: 'not found' });
  res.json(booking);
});

app.post('/bookings', async (req, res) => {
  const booking = await bookings.create(req.body);
  const receipt = jwt.sign({ id: booking.id }, process.env.SIGNING_KEY, { algorithm: 'RS256' });
  res.status(201).json({ booking, receipt });
});

module.exports = app;
