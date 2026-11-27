"use client";

import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  type TooltipContentProps,
  type TooltipValueType,
} from "recharts";

import type { CategoryCoverage } from "@/lib/results";

// A radar needs at least three axes to draw a shape.
const MIN_RADAR_AXES = 3;

function isCategoryCoverage(value: unknown): value is CategoryCoverage {
  return typeof value === "object" && value !== null && "coverage" in value && "label" in value;
}

function coverageText(item: CategoryCoverage): string {
  return `${item.matched} compétence${item.matched > 1 ? "s" : ""} sur ${item.required}`;
}

function CoverageTooltip({
  active,
  payload,
}: TooltipContentProps<TooltipValueType, string | number>) {
  const datum: unknown = payload?.[0]?.payload;
  if (!active || !isCategoryCoverage(datum)) return null;
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-md">
      <p className="font-medium">{datum.label}</p>
      <p className="text-muted-foreground">
        <span className="font-semibold tabular-nums text-foreground">{datum.coverage} %</span>
        {" · "}
        {coverageText(datum)}
      </p>
    </div>
  );
}

function CoverageBars({ data }: { data: CategoryCoverage[] }) {
  return (
    <ul className="space-y-4">
      {data.map((item) => (
        <li key={item.category} className="space-y-1.5">
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="font-medium">{item.label}</span>
            <span className="tabular-nums text-muted-foreground">
              {item.coverage} % · {coverageText(item)}
            </span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-primary"
              style={{ width: `${item.coverage}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

export function CategoryRadar({ data }: { data: CategoryCoverage[] }) {
  if (data.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        Aucune compétence identifiable n’a été détectée dans l’offre.
      </p>
    );
  }
  if (data.length < MIN_RADAR_AXES) return <CoverageBars data={data} />;

  return (
    <figure>
      <div className="h-80 w-full" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <RadarChart
            data={data}
            outerRadius="72%"
            margin={{ top: 8, right: 24, bottom: 8, left: 24 }}
          >
            <PolarGrid stroke="hsl(var(--border))" />
            <PolarAngleAxis
              dataKey="label"
              tickSize={14}
              tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 12 }}
            />
            <PolarRadiusAxis domain={[0, 100]} tickCount={5} tick={false} axisLine={false} />
            <Radar
              name="Couverture"
              dataKey="coverage"
              stroke="hsl(var(--primary))"
              strokeWidth={2}
              fill="hsl(var(--primary))"
              fillOpacity={0.15}
              dot={{
                r: 4,
                fill: "hsl(var(--primary))",
                strokeWidth: 2,
                stroke: "hsl(var(--card))",
              }}
              activeDot={{ r: 6, stroke: "hsl(var(--card))", strokeWidth: 2 }}
            />
            <Tooltip content={CoverageTooltip} cursor={false} />
          </RadarChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="text-center text-xs text-muted-foreground">
        Part des compétences demandées par l’offre présentes dans le CV, par catégorie (0 au centre,
        100 % au bord).
      </figcaption>
      <table className="sr-only">
        <caption>Couverture des compétences par catégorie</caption>
        <thead>
          <tr>
            <th scope="col">Catégorie</th>
            <th scope="col">Couverture</th>
            <th scope="col">Compétences trouvées</th>
          </tr>
        </thead>
        <tbody>
          {data.map((item) => (
            <tr key={item.category}>
              <th scope="row">{item.label}</th>
              <td>{item.coverage} %</td>
              <td>{coverageText(item)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
