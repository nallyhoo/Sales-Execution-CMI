# Road routes

The GPS visit sequence uses OSRM driving routes for consecutive valid GPS stops. `reference/road_routing.json` enables the public endpoint with the user's permission. Only coordinate pairs are transmitted; names, employee IDs, notes and timestamps are not included.

Road geometry and distances are estimates, not observed travel paths or actual mileage. Kilometres are derived from OSRM metres. Routes must snap within 500 metres of both locations; unavailable routes stay dashed without a road distance. GPS snaps over 100 metres are flagged in the timeline.

Requests are serialized and limited to fewer than one per second. Successful directional coordinate pairs are cached locally in `data/road_routes.db` for 30 days. Only the selected salesperson's displayed journey is requested. Retry road routes retries failures and reuses cached successes.

To disable external routing set `allow_external` to false in `reference/road_routing.json`. A private OSRM server can be selected with a loopback `base_url`, e.g. `http://127.0.0.1:5000`. A new configuration is used on the next route request; reload the page to refresh its routing status.

API reference: https://project-osrm.org/docs/v26.6.1/http
