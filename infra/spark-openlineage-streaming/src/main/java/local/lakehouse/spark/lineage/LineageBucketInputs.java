package local.lakehouse.spark.lineage;

import io.openlineage.client.OpenLineage;
import io.openlineage.client.OpenLineageClientUtils;
import io.openlineage.client.transports.EventTransformer;
import io.openlineage.spark.shaded.com.fasterxml.jackson.databind.JsonNode;
import io.openlineage.spark.shaded.com.fasterxml.jackson.databind.ObjectMapper;
import io.openlineage.spark.shaded.com.fasterxml.jackson.databind.node.ArrayNode;
import io.openlineage.spark.shaded.com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Merges the per-file inputs of a job that reads the platform's lineage bucket.
 *
 * <p>A Spark file stream names every file it reads as its own input dataset and column-lineage
 * source, so the audit product's lineage bronze job (which reads the lineage events) wrote events
 * that grew with the number of files read: about 11 MB for 2,800 files, three times per run. In
 * the lineage bucket's namespace, this transformer cuts {@code /<yyyy-mm-dd>/<run-uuid>[/<ms>.json]}
 * from dataset names (one input per {@code <product>/<environment>} remains) and merges the
 * duplicate inputs and column-lineage sources, combining their transformations. Every other
 * dataset and facet is left as it is. Never throws: an event it can't read passes unchanged.
 *
 * <p>Configured as OpenLineage's {@code transform} transport around the S3 transport; property
 * {@code namespace} (default {@code s3://lakehouse-lineage}).
 */
public final class LineageBucketInputs implements EventTransformer {
  private static final Logger LOG = LoggerFactory.getLogger(LineageBucketInputs.class);
  private static final Pattern RUN_SUFFIX =
      Pattern.compile("/[0-9]{4}-[0-9]{2}-[0-9]{2}/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(/[^/]+)?$");
  private final ObjectMapper mapper = OpenLineageClientUtils.newObjectMapper();
  private String namespace = "s3://lakehouse-lineage";

  @Override
  public void initialize(Map<String, String> properties) {
    if (properties != null && properties.get("namespace") != null) {
      namespace = properties.get("namespace");
    }
  }

  @Override
  public OpenLineage.RunEvent transform(OpenLineage.RunEvent event) {
    try {
      JsonNode root = mapper.readTree(OpenLineageClientUtils.toJson(event));
      if (!(root instanceof ObjectNode) || !mentionsBucket(root)) {
        return event;
      }
      mergeDatasets((ObjectNode) root, "inputs");
      JsonNode outputs = root.get("outputs");
      if (outputs instanceof ArrayNode) {
        for (JsonNode output : outputs) {
          JsonNode fields = output.path("facets").path("columnLineage").path("fields");
          if (fields instanceof ObjectNode) {
            Iterator<Map.Entry<String, JsonNode>> entries = fields.fields();
            while (entries.hasNext()) {
              JsonNode field = entries.next().getValue();
              if (field instanceof ObjectNode && field.get("inputFields") instanceof ArrayNode) {
                ((ObjectNode) field).set("inputFields", mergeFields((ArrayNode) field.get("inputFields")));
              }
            }
          }
          JsonNode lineage = output.path("facets").path("columnLineage");
          if (lineage instanceof ObjectNode && lineage.get("dataset") instanceof ArrayNode) {
            ((ObjectNode) lineage).set("dataset", mergeFields((ArrayNode) lineage.get("dataset")));
          }
        }
      }
      return OpenLineageClientUtils.runEventFromJson(mapper.writeValueAsString(root));
    } catch (Exception | LinkageError error) {
      LOG.debug("Lineage event left unchanged: {}", error.toString());
      return event;
    }
  }

  private boolean mentionsBucket(JsonNode root) {
    return root.toString().contains("\"" + namespace + "\"");
  }

  String collapse(String name) {
    return name == null ? null : RUN_SUFFIX.matcher(name).replaceFirst("");
  }

  private void mergeDatasets(ObjectNode root, String key) {
    JsonNode datasets = root.get(key);
    if (!(datasets instanceof ArrayNode)) {
      return;
    }
    Map<String, JsonNode> kept = new LinkedHashMap<>();
    for (JsonNode dataset : datasets) {
      if (dataset instanceof ObjectNode && namespace.equals(dataset.path("namespace").asText())) {
        ((ObjectNode) dataset).put("name", collapse(dataset.path("name").asText()));
      }
      kept.putIfAbsent(dataset.path("namespace").asText() + "\u0000" + dataset.path("name").asText(), dataset);
    }
    ArrayNode merged = mapper.createArrayNode();
    kept.values().forEach(merged::add);
    root.set(key, merged);
  }

  /** Column-lineage sources merged by namespace, name and field; transformations combined without repeats. */
  private ArrayNode mergeFields(ArrayNode fields) {
    Map<String, ObjectNode> kept = new LinkedHashMap<>();
    Map<String, Set<String>> seen = new LinkedHashMap<>();
    for (JsonNode node : fields) {
      if (!(node instanceof ObjectNode)) {
        continue;
      }
      ObjectNode field = (ObjectNode) node;
      if (namespace.equals(field.path("namespace").asText())) {
        field.put("name", collapse(field.path("name").asText()));
      }
      String key = field.path("namespace").asText() + "\u0000" + field.path("name").asText() + "\u0000" + field.path("field").asText();
      ObjectNode first = kept.get(key);
      if (first == null) {
        kept.put(key, field);
        Set<String> transformations = new LinkedHashSet<>();
        if (field.get("transformations") instanceof ArrayNode) {
          field.get("transformations").forEach(t -> transformations.add(t.toString()));
        }
        seen.put(key, transformations);
        continue;
      }
      if (field.get("transformations") instanceof ArrayNode) {
        ArrayNode target = first.get("transformations") instanceof ArrayNode ? (ArrayNode) first.get("transformations") : first.putArray("transformations");
        for (JsonNode transformation : field.get("transformations")) {
          if (seen.get(key).add(transformation.toString())) {
            target.add(transformation);
          }
        }
      }
    }
    ArrayNode merged = mapper.createArrayNode();
    kept.values().forEach(merged::add);
    return merged;
  }
}
