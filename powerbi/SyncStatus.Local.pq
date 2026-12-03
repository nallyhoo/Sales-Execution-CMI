// Create a second Blank Query named SyncStatus.
let
    ProjectFolder = "C:\Users\JS\OneDrive\Desktop\telegram_scraping",
    Source = Csv.Document(File.Contents(ProjectFolder & "\output\powerbi\sync_state.csv"),
        [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Types = Table.TransformColumnTypes(Headers, {
        {"group_id", type text}, {"last_success_utc", type datetime},
        {"window_start_utc", type datetime}, {"window_end_utc", type datetime},
        {"visits_in_window", Int64.Type}}, "en-US")
in
    Types
