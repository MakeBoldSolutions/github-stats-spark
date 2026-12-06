import PropTypes from "prop-types";
import ChartWrapper from "@/components/Visualizations/ChartWrapper";

/**
 * Alerts opened and resolved each month, with the open total at month end.
 * The same figures are listed in a table beside it for screen readers.
 */
function AlertTrendChart({ trend }) {
  const data = {
    labels: trend.map((entry) => entry.month),
    datasets: [
      {
        type: "line",
        label: "Open at month end",
        data: trend.map((entry) => entry.openTotal),
        borderColor: "#2f5a8f",
        backgroundColor: "#2f5a8f",
        yAxisID: "y",
        tension: 0.2,
      },
      {
        label: "Opened",
        data: trend.map((entry) => entry.opened),
        backgroundColor: "#a8321a",
        yAxisID: "y",
      },
      {
        label: "Resolved",
        data: trend.map((entry) => entry.resolved),
        backgroundColor: "#2f6f4c",
        yAxisID: "y",
      },
    ],
  };
  return (
    <ChartWrapper
      type="bar"
      data={data}
      title="Alerts by month"
      maxDataPoints={trend.length}
      enableHorizontalScroll={false}
      options={{
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
      }}
    />
  );
}

AlertTrendChart.propTypes = {
  trend: PropTypes.arrayOf(
    PropTypes.shape({
      month: PropTypes.string.isRequired,
      opened: PropTypes.number.isRequired,
      resolved: PropTypes.number.isRequired,
      openTotal: PropTypes.number.isRequired,
    }),
  ).isRequired,
};

export default AlertTrendChart;
