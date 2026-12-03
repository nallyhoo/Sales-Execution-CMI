// Future SQL Server connection. Use Get Data > SQL Server > DirectQuery first.
// Replace these placeholders with your server/database and actual schema.
let
    Source = Sql.Database("YOUR_SERVER", "YOUR_DATABASE"),
    Visits = Source{[Schema="dbo", Item="sales_visits"]}[Data]
in
    Visits
