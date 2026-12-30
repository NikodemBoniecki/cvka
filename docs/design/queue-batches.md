# Durable Queue batches

Queue batches are persisted operations. Creating a batch stores the full ordered
offer list before the worker starts; each offer keeps its status, prepared
questions, selectable `contexts`, submitted answers, analysis fingerprint, child
QueueItem ID, result, and error. The `contexts` array is copied from the prepare
response without reshaping. Older checkpoints that lack it read back with an
empty array while their original question payload remains unchanged.
`GET /api/v1/jobs/queue/batches/{batch_id}` returns this snapshot so a client can
restore the active offer and any unanswered questions after a refresh or a later
return.

The API worker prepares questions and tailors offers without depending on an
open browser tab. It advances the batch in input order. If an offer fails, it
keeps that offer marked `failed` with its error and advances to the next offer;
failed offers are not retried automatically. After the batch completes, a user
can retry an individual failed offer with
`POST /api/v1/jobs/queue/batches/{batch_id}/offers/{offer_index}/retry`. This
reactivates only that offer and its existing QueueItem, or reruns preparation
when failure happened before a QueueItem was created.
