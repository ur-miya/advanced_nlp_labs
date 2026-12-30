# Rate limiting algorithms

## Fixed window
The counter resets at the start of each interval. It is simple and cheap, but a burst at the boundary of two windows can double the allowed rate.

## Sliding window
The limiter counts requests in the last N seconds, which removes the boundary burst at the cost of storing timestamps or weighted counters.

## Token bucket
Tokens are added at a constant rate and each request consumes one. The bucket size defines the allowed burst, so this algorithm suits APIs with spiky traffic.
