# Tools check

- PASS: l0_overview lists every catalog document (56)
- PASS: l0_list pages through all documents without gaps (3 pages)
- PASS: search L1/fulltext returns hits with ids and open hints (5 hits)
- PASS: search L1/grep returns hits with ids and open hints (5 hits)
- PASS: search L1/vector returns hits with ids and open hints (5 hits)
- PASS: search L2/fulltext returns hits with ids and open hints (2 hits)
- PASS: search L2/grep returns hits with ids and open hints (1 hits)
- PASS: search L2/vector returns hits with ids and open hints (5 hits)
- PASS: grep L2 finds ERR-4721 at the exact line (36)
- PASS: grep honours case_sensitive (no hit for lower case)
- PASS: grep regex finds both ERR codes (2)
- PASS: L0->L1: toc section contains the fact line
- PASS: L1->L2: l2_read returns the fact sentence
- PASS: l2_fragment returns neighbours and the way back to L1
- PASS: scan L2/grep over operations/runbooks finds exactly the 7 documents over 3 pages (True, hits 7)
- PASS: scan L2/fulltext over operations/runbooks finds exactly the 7 documents over 3 pages (True, hits 7)
- PASS: scan refuses the vector method
- PASS: search is limited (3 of 7) and says so; scan is the way to the rest
- PASS: scan L1/grep reaches every document in a one-folder scope
- PASS: unknown id is an observation, not an exception

- failed: 0 of 20
