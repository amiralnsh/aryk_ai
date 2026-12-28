// Модели данных, совпадающие с ответами ARYK.AI API (aryk_ai_bot/api.py):
//   GET /api/vr/scene, GET /api/vr/incident/{id}, POST /api/cluster/{id}/status
using System.Collections.Generic;
using Newtonsoft.Json.Linq;

namespace ArykVR.Data
{
    public class GeoPoint
    {
        public double lat;
        public double lon;
    }

    public class AiInfo
    {
        public string category;
        public string priority;
        public string summary;
        public string recommended_action;
        public double? confidence;
        public bool? duplicate_hint;
        public string status;
        public string error;
        public string processed_at;
    }

    public class ReportInfo
    {
        public int id;
        public int? cluster_id;
        public string username;
        public string text;
        public string lang;
        public double? lat;
        public double? lon;
        public string created_at;
        public List<string> photos = new List<string>();
        public List<string> photo_urls = new List<string>();
        public string address_line;
        public string district;
        public string source_type;
        public string auto_sensor_id;
        public AiInfo ai = new AiInfo();
    }

    public class WeatherInfo
    {
        public int code;
        public string label;
        public string icon;
        public string summary;
    }

    public class ForecastSection
    {
        public string section_key;
        public int? source_cluster_id;
        public string address_line;
        public string district;
        public double lat;
        public double lon;
        public double risk_score;
        public string risk_level;
        public string possible_issue;
        public string ai_summary;
        public List<JToken> recommendations = new List<JToken>();
        public string weather_summary;
        public string history_summary;
        // заполняются в /api/vr/incident/{id}
        public string date;
        public WeatherInfo weather;
    }

    public class ForecastDay
    {
        public string date;
        public string headline;
        public string summary;
        public bool has_risk;
        public WeatherInfo weather = new WeatherInfo();
        public List<ForecastSection> sections = new List<ForecastSection>();
    }

    public class Incident
    {
        public int cluster_id;
        public string status;
        public GeoPoint centroid = new GeoPoint();
        public string address_line;
        public string district;
        public string source_type;
        public string first_report_at;
        public string last_report_at;
        public int reports_count;
        public string latest_report_text;
        public AiInfo latest_ai = new AiInfo();
        public List<ReportInfo> reports = new List<ReportInfo>();
        public List<string> photo_urls = new List<string>();
        public List<ForecastSection> forecast; // только в детальной карточке
    }

    public class TopPrediction
    {
        public string risk_date;
        public string risk_level;
        public double? risk_score;
    }

    public class Overview
    {
        public int incidents_total;
        public int open_total;
        public int in_progress_total;
        public int resolved_total;
        public int reports_total;
        public int ai_processed_total;
        public int urgent_ai_total;
        public int crews_total;
        public TopPrediction top_prediction;
        public string generated_at;
    }

    public class RouteStop
    {
        public int seq;
        public string type;
        public int? cluster_id;
        public double? lat;
        public double? lon;
        public string status;
        public string eta_start;
        public int? travel_sec;
        public int? service_sec;
    }

    public class Crew
    {
        public int id;
        public string name;
        public GeoPoint depot = new GeoPoint();
        public string planned_at;
        public List<RouteStop> stops = new List<RouteStop>();
        public List<List<double>> route_geometry = new List<List<double>>(); // [[lat, lon], ...]
    }

    public class SceneData
    {
        public string generated_at;
        public Overview overview = new Overview();
        public List<Incident> incidents = new List<Incident>();
        public List<ForecastDay> predictions = new List<ForecastDay>();
        public List<Crew> crews = new List<Crew>();
    }
}
