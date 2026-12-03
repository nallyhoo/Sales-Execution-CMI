// Power BI Desktop: Blank Query > Advanced Editor. Name this query Visits.
// Edit ProjectFolder if you move the project. Import mode only; press Refresh for updates.
let
    ProjectFolder = "C:\Users\JS\OneDrive\Desktop\telegram_scraping",
    Source = Csv.Document(File.Contents(ProjectFolder & "\output\powerbi\sales_visits.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Types = Table.TransformColumnTypes(Headers, {
        {"visit_id", type text}, {"group_id", type text}, {"sender_id", type text},
        {"message_id", type text}, {"location_message_id", type text},
        {"region", Int64.Type}, {"visit_date", type date},
        {"visit_time_local", type datetime}, {"visit_time_utc", type datetime},
        {"location_time_local", type datetime}, {"updated_at_utc", type datetime},
        {"latitude", type number}, {"longitude", type number},
        {"gps_match_seconds", Int64.Type}, {"photo_count", Int64.Type},
        {"contact", type text}, {"employee_id", type text}}, "en-US")
in
    Types
