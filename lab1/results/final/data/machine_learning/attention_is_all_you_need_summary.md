# Attention Is All You Need: summary

The Transformer replaces recurrence with self-attention. Each token builds a query, a key and a value vector; attention weights are the softmax of scaled dot products between queries and keys.

## Key ideas
- Multi-head attention lets the model look at several relationships at once.
- Positional encodings inject word order, because attention itself is order-agnostic.
- Training is parallel across the sequence, which makes it much faster than an RNN.

## Why it matters
Almost every modern language model, including GPT-style decoders and BERT-style encoders, is a Transformer variant.
