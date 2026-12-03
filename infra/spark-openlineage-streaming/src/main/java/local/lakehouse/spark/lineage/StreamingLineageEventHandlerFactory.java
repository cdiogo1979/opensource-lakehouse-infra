package local.lakehouse.spark.lineage;

import io.openlineage.spark.agent.lifecycle.plan.column.ColumnLevelLineageVisitor;
import io.openlineage.spark.api.OpenLineageContext;
import io.openlineage.spark.api.OpenLineageEventHandlerFactory;
import java.util.Collection;
import java.util.List;

/** Adds {@link StreamingRelationColumnLineageVisitor} to OpenLineage (loaded through {@code ServiceLoader}). */
public final class StreamingLineageEventHandlerFactory implements OpenLineageEventHandlerFactory {
  @Override
  public Collection<ColumnLevelLineageVisitor> createColumnLevelLineageVisitors(OpenLineageContext context) {
    return List.of(new StreamingRelationColumnLineageVisitor());
  }
}
