package local.lakehouse.spark.lineage;

import io.openlineage.client.utils.DatasetIdentifier;
import io.openlineage.client.utils.TransformationInfo;
import io.openlineage.spark.agent.lifecycle.plan.column.ColumnLevelLineageContext;
import io.openlineage.spark.agent.lifecycle.plan.column.ColumnLevelLineageVisitor;
import io.openlineage.spark3.agent.utils.PlanUtils3;
import java.lang.reflect.Method;
import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.Deque;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.Optional;
import java.util.Set;
import org.apache.spark.Dependency;
import org.apache.spark.Partition;
import org.apache.spark.rdd.RDD;
import org.apache.spark.sql.SparkSession;
import org.apache.spark.sql.catalyst.expressions.Attribute;
import org.apache.spark.sql.catalyst.expressions.PythonUDF;
import org.apache.spark.sql.catalyst.plans.logical.BaseEvalPython;
import org.apache.spark.sql.catalyst.plans.logical.LogicalPlan;
import org.apache.spark.sql.connector.catalog.CatalogPlugin;
import org.apache.spark.sql.connector.catalog.Identifier;
import org.apache.spark.sql.connector.catalog.TableCatalog;
import org.apache.spark.sql.connector.read.InputPartition;
import org.apache.spark.sql.execution.LogicalRDD;
import org.apache.spark.sql.execution.datasources.v2.DataSourceRDDPartition;
import org.apache.spark.sql.execution.datasources.v2.StreamingDataSourceV2Relation;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import scala.collection.JavaConverters;

/**
 * Column lineage OpenLineage 1.55 misses: streaming reads of catalog tables, and Python UDFs.
 *
 * <p>OpenLineage 1.55 resolves input columns only for batch relations, so a {@code foreachBatch}
 * job that MERGEs its micro-batch showed column lineage only from its own target. The micro-batch
 * reaches the write in one of two forms, both handled here:
 *
 * <ul>
 *   <li>a {@code StreamingDataSourceV2Relation} with its catalog and identifier;
 *   <li>a {@code LogicalRDD} (Spark 3.5 wraps every {@code foreachBatch} batch in one) whose RDD
 *       reads Iceberg {@code SparkInputPartition}s of one table.
 * </ul>
 *
 * <p>The table is named exactly as OpenLineage names a batch read of it
 * ({@link PlanUtils3#getDatasetIdentifier}), and every output column that exists in the table is
 * added as an input field; OpenLineage's expression visitors carry it on to the written columns.
 * Never throws: anything else is left to OpenLineage.
 */
public final class StreamingRelationColumnLineageVisitor implements ColumnLevelLineageVisitor {
  private static final Logger LOG = LoggerFactory.getLogger(StreamingRelationColumnLineageVisitor.class);
  private static final int MAX_RDDS = 200;

  @Override
  public void collectInputs(ColumnLevelLineageContext context, LogicalPlan node) {
    try {
      if (node instanceof StreamingDataSourceV2Relation) {
        fromStreamingRelation(context, (StreamingDataSourceV2Relation) node);
      } else if (node instanceof LogicalRDD) {
        fromLogicalRdd(context, (LogicalRDD) node);
      }
    } catch (Exception | LinkageError error) {
      LOG.debug("No column inputs for a streaming read: {}", error.toString());
    }
  }

  private static void fromStreamingRelation(ColumnLevelLineageContext context, StreamingDataSourceV2Relation relation) throws Exception {
    if (relation.catalog().isEmpty() || relation.identifier().isEmpty() || !(relation.catalog().get() instanceof TableCatalog)) {
      return;
    }
    TableCatalog catalog = (TableCatalog) relation.catalog().get();
    Identifier identifier = relation.identifier().get();
    addInputs(context, catalog, identifier, relation.output(), null);
  }

  private static void fromLogicalRdd(ColumnLevelLineageContext context, LogicalRDD node) throws Exception {
    Set<org.apache.iceberg.Table> tables = icebergTables(node.rdd());
    if (tables.size() != 1) {
      return;
    }
    org.apache.iceberg.Table table = tables.iterator().next();
    String[] parts = table.name().split("\\.");
    Optional<SparkSession> session = context.getOlContext().getSparkSession();
    if (parts.length < 3 || session.isEmpty()) {
      return;
    }
    CatalogPlugin plugin = session.get().sessionState().catalogManager().catalog(parts[0]);
    if (!(plugin instanceof TableCatalog)) {
      return;
    }
    Identifier identifier = Identifier.of(Arrays.copyOfRange(parts, 1, parts.length - 1), parts[parts.length - 1]);
    addInputs(context, (TableCatalog) plugin, identifier, node.output(), table.schema());
  }

  private static void addInputs(ColumnLevelLineageContext context, TableCatalog catalog, Identifier identifier,
                                scala.collection.Seq<Attribute> output, org.apache.iceberg.Schema schema) throws Exception {
    Optional<DatasetIdentifier> dataset = PlanUtils3.getDatasetIdentifier(
        context.getOlContext(), catalog, identifier, catalog.loadTable(identifier).properties());
    if (dataset.isEmpty()) {
      return;
    }
    for (Attribute attribute : JavaConverters.seqAsJavaList(output)) {
      if (schema == null || schema.caseInsensitiveFindField(attribute.name()) != null) {
        context.getBuilder().addInput(attribute.exprId(), dataset.get(), attribute.name());
      }
    }
  }

  /** The Iceberg tables read by an RDD and its ancestors (through {@code DataSourceRDD} partitions). */
  private static Set<org.apache.iceberg.Table> icebergTables(RDD<?> root) throws Exception {
    Set<org.apache.iceberg.Table> tables = new LinkedHashSet<>();
    Set<String> names = new HashSet<>();
    Deque<RDD<?>> pending = new ArrayDeque<>();
    pending.push(root);
    int seen = 0;
    while (!pending.isEmpty() && seen++ < MAX_RDDS) {
      RDD<?> rdd = pending.pop();
      for (Partition partition : rdd.partitions()) {
        if (partition instanceof DataSourceRDDPartition) {
          for (InputPartition input : JavaConverters.seqAsJavaList(((DataSourceRDDPartition) partition).inputPartitions())) {
            if (input.getClass().getName().equals("org.apache.iceberg.spark.source.SparkInputPartition")) {
              Method method = input.getClass().getMethod("table");
              method.setAccessible(true);
              org.apache.iceberg.Table table = (org.apache.iceberg.Table) method.invoke(input);
              if (names.add(table.name())) {
                tables.add(table);
              }
            }
          }
        }
      }
      for (Dependency<?> dependency : JavaConverters.seqAsJavaList(rdd.dependencies())) {
        pending.push(dependency.rdd());
      }
    }
    return tables;
  }

  @Override
  public void collectOutputs(ColumnLevelLineageContext context, LogicalPlan node) {
    // A source only: outputs come from the write node.
  }

  /**
   * Python UDFs ({@code BatchEvalPython}, {@code ArrowEvalPython}): OpenLineage doesn't traverse these
   * nodes, so a column computed by a UDF lost its sources. Each UDF result depends on every column
   * its arguments read, as a transformation.
   */
  @Override
  public void collectExpressionDependencies(ColumnLevelLineageContext context, LogicalPlan node) {
    try {
      if (!(node instanceof BaseEvalPython)) {
        return;
      }
      BaseEvalPython eval = (BaseEvalPython) node;
      java.util.List<PythonUDF> udfs = JavaConverters.seqAsJavaList(eval.udfs());
      java.util.List<Attribute> results = JavaConverters.seqAsJavaList(eval.resultAttrs());
      for (int index = 0; index < Math.min(udfs.size(), results.size()); index++) {
        PythonUDF udf = udfs.get(index);
        for (Attribute input : JavaConverters.seqAsJavaList(udf.references().toSeq())) {
          context.getBuilder().addDependency(results.get(index).exprId(), input.exprId(), udf.name(), TransformationInfo.transformation());
        }
      }
    } catch (Exception | LinkageError error) {
      LOG.debug("No column dependencies for a Python UDF node: {}", error.toString());
    }
  }
}
