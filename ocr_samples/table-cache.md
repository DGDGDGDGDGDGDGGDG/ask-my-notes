## Cache replacement policies

A cache of 4 blocks receives 12 requests. The hit rate is 41.7% under LRU.

| Policy | Evicts | Hits | Hit rate |
|---|---|---|---|
| FIFO | Oldest block loaded | 3 | 25.0% |
| LRU | Least recently used block | 5 | 41.7% |
| LFU | Least frequently used block | 4 | 33.3% |
| Random | Any block | 2 | 16.7% |

Note: hit rate = hits / 12, rounded to 1 decimal place.
